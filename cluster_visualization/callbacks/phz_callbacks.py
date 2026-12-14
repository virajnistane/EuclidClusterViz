"""
PHZ (Photometric Redshift) callbacks for cluster visualization.

Handles PHZ_PDF plot updates when clicking on CATRED data points,
including redshift probability distribution visualization and related UI interactions.
"""

import dash  # type: ignore[import]
import numpy as np
import plotly.graph_objs as go  # type: ignore[import]
from dash import Input, Output, State
from loguru import logger

from cluster_visualization.src.data.catalog_matcher import match_by_id, spec_z_values
from cluster_visualization.src.data.galaxy_catalog import CLUSTER
from cluster_visualization.src.visualization.catalog_traces import MATCH_PREFIX, trace_meta
from cluster_visualization.src.visualization.figures import PHZ_EMPTY_META
from cluster_visualization.src.visualization.trace_registry import TraceRegistry, TraceType

try:
    from cluster_visualization.callbacks.utils import get_idclusters_array
except ImportError:
    logger.warning(
        "Could not import get_idclusters_array from utils. "
        "PHZ cluster-data ID filtering may be affected."
    )


# Plot style shared by the analysis tabs (matches the sidebar's quiet palette)
PLOT_ACCENT = "#2b5797"
PLOT_INK = "#1d2127"
PLOT_MUTED = "#59616b"
PLOT_GRID = "#e6e9ee"
SPEC_Z_COLOR = "#b5482c"  # catalog spec-z line on the p(z) plot (dashed, so not colour alone)
PLOT_BASE = dict(
    template="plotly_white",
    font=dict(family="system-ui, -apple-system, Segoe UI, Roboto, sans-serif", size=12, color=PLOT_INK),
    paper_bgcolor="#ffffff",
    plot_bgcolor="#ffffff",
)
PLOT_LAYOUT = dict(
    template="plotly_white",
    font=dict(family="system-ui, -apple-system, Segoe UI, Roboto, sans-serif", size=12, color=PLOT_INK),
    margin=dict(l=48, r=16, t=56, b=44),
    xaxis=dict(gridcolor=PLOT_GRID, zeroline=False),
    yaxis=dict(gridcolor=PLOT_GRID, zeroline=False),
    paper_bgcolor="#ffffff",
    plot_bgcolor="#ffffff",
)

class PHZCallbacks:
    """Handles PHZ_PDF plot callbacks"""

    def __init__(self, app, catred_handler=None, data_loader=None, catalog_registry=None):
        """
        Initialize PHZ callbacks.

        Args:
            app: Dash application instance
            catred_handler: CATREDHandler instance for CATRED data operations (optional)
            data_loader: DataLoader instance for merged catalog access (optional)
            catalog_registry: CatalogRegistry, to look up a clicked galaxy catalog marker
                in CATRED by its OBJECT_ID (optional)
        """
        self.app = app
        self.catred_handler = catred_handler
        self.data_loader = data_loader
        self.catalog_registry = catalog_registry

        # Fallback attributes for backward compatibility
        self.current_catred_data = None
        # What the Cluster data plots were last drawn from (skips identical redraws)
        self._cluster_data_key_last = None

        self.setup_callbacks()

    def setup_callbacks(self):
        """Setup all PHZ-related callbacks"""
        self._setup_phz_pdf_callback()
        self._setup_default_subtab_callback()
        self._setup_galaxy_z_callback()
        self._setup_cluster_data_callback()

    def _setup_phz_pdf_callback(self):
        """Setup callback for handling clicks on CATRED data points to show PHZ_PDF"""

        @self.app.callback(
            [
                Output("phz-pdf-plot", "figure", allow_duplicate=True),
                # Bring the p(z) into view: PHZ Analysis tab, CATRED Data sub-tab
                Output("analysis-tabs", "active_tab", allow_duplicate=True),
                Output("phz-inner-tabs", "active_tab", allow_duplicate=True),
            ],
            [Input("cluster-plot", "clickData")],
            [
                dash.dependencies.State("cluster-plot", "figure"),  # names the clicked trace
                dash.dependencies.State("algorithm-dropdown", "value"),  # tile data for lookups
            ],
            prevent_initial_call=True,
        )
        def update_phz_pdf_plot(clickData, current_figure, algorithm=None):
            if not clickData:
                return dash.no_update, dash.no_update, dash.no_update

            # Name of the clicked trace (Scattergl clickData has no traceName)
            clicked_trace_name = self._clicked_trace_name(clickData, current_figure)

            # Cluster markers (and the highlight ring on the selected one) open the
            # Cluster tools tab (cluster_modal_callbacks); anything else that is not a
            # CATRED/member point is an invalid click: show PHZ Analysis > Cluster data
            kind = self._clicked_trace_kind(clickData, current_figure)
            if kind in (TraceType.CLUSTER, TraceType.SELECTED_CLUSTER):
                return dash.no_update, dash.no_update, dash.no_update
            if kind is TraceType.GALAXY_CATALOG:
                return self._catalog_galaxy_pz(clickData, current_figure, algorithm)
            if kind is not self.UNKNOWN_TRACE and kind not in (
                TraceType.CATRED, TraceType.MEMBERS, TraceType.CATALOG_MATCH
            ):
                logger.debug("Click on '{}' (not a cluster or CATRED point)", clicked_trace_name)
                return self.DEFAULT_TABS

            # CATRED click data lives in several places: tile/box traces built by the
            # background render worker are only in the shared diskcache, while Members
            # traces are added to catred_handler in this process. Use the source that
            # holds the clicked trace.
            current_catred_data, data_source = self._catred_data_for_trace(clicked_trace_name)
            if not current_catred_data:
                logger.debug("CATRED click on '{}': no CATRED data available", clicked_trace_name)
                return self.DEFAULT_TABS

            try:
                # Extract click information
                clicked_point = clickData["points"][0]

                # Clicks on cluster markers or other non-CATRED traces are handled elsewhere
                # (cluster modal); don't hijack the analysis tabs for them. Match by exact
                # trace name: substring checks fail on cluster traces like
                # "PZWAV (Merged, near CATRED)".
                if clicked_trace_name != "Unknown" and clicked_trace_name not in current_catred_data:
                    return self.DEFAULT_TABS

                # Get coordinates for matching
                clicked_x = clicked_point.get("x")
                clicked_y = clicked_point.get("y")

                # Get point index from pointNumber (more reliable than customdata)
                point_number = clicked_point.get("pointNumber", None)
                logger.debug(
                    "CATRED click: trace '{}' ({} data), point {}, curve {}, at ({}, {})",
                    clicked_trace_name, data_source, point_number,
                    clicked_point.get("curveNumber"), clicked_x, clicked_y,
                )

                # Search through stored CATRED data to find the matching trace
                found_catred_data = None
                point_index = None

                # First, try to match the exact clicked trace name if it's a CATRED/Members trace
                if (
                    clicked_trace_name != "Unknown"
                    and self._has_click_data(clicked_trace_name)
                    and clicked_trace_name in current_catred_data
                ):
                    catred_data = current_catred_data[clicked_trace_name]

                    # Use pointNumber (most reliable - it's the index in the trace array)
                    if point_number is not None and point_number < len(catred_data["ra"]):
                        found_catred_data = catred_data
                        point_index = point_number
                    # Fallback to coordinate matching if pointNumber not available
                    elif clicked_x is not None and clicked_y is not None:
                        for i, (x, y) in enumerate(zip(catred_data["ra"], catred_data["dec"])):
                            distance = ((x - clicked_x) ** 2 + (y - clicked_y) ** 2) ** 0.5
                            if distance < 1e-6:  # Tight tolerance for direct match
                                found_catred_data = catred_data
                                point_index = i
                                break

                # If direct match failed, search through all CATRED traces
                if not found_catred_data:
                    for trace_name, catred_data in current_catred_data.items():

                        # Check if this is a CATRED or Members trace
                        # Only the clicked trace can supply the point (see guard above)
                        if trace_name == clicked_trace_name and self._has_click_data(trace_name):

                            # Match by coordinates only: pointNumber indexes the clicked trace,
                            # which is not this one, so it can't be used as a row index here.
                            if clicked_x is not None and clicked_y is not None:
                                best_match_index = None
                                best_distance = float("inf")

                                for i, (x, y) in enumerate(
                                    zip(catred_data["ra"], catred_data["dec"])
                                ):
                                    distance = ((x - clicked_x) ** 2 + (y - clicked_y) ** 2) ** 0.5
                                    if (
                                        distance < 0.001 and distance < best_distance
                                    ):  # Relaxed tolerance
                                        best_match_index = i
                                        best_distance = distance

                                if best_match_index is not None:
                                    found_catred_data = catred_data
                                    point_index = best_match_index
                                    break

                if found_catred_data and point_index is not None:
                    logger.debug("CATRED click matched point {} of '{}'", point_index, clicked_trace_name)

                    # Get PHZ_PDF data for this point
                    phz_pdf = found_catred_data["phz_pdf"][point_index]
                    ra = found_catred_data["ra"][point_index]
                    dec = found_catred_data["dec"][point_index]
                    phz_mode_1 = found_catred_data["phz_mode_1"][point_index]
                    phz_median = found_catred_data["phz_median"][point_index]

                    if clicked_trace_name.startswith("Members"):
                        self._log_member_click(clicked_trace_name, found_catred_data, point_index)

                    # Catalog matches carry their galaxy's spec-z
                    def value(key):
                        values = found_catred_data.get(key)
                        return values[point_index] if values and point_index < len(values) else None

                    plot = self._create_phz_pdf_plot(
                        phz_pdf, ra, dec, phz_mode_1, phz_median,
                        spec_z=value("spec_z"), spec_z_err=value("spec_z_err"), spec_label=value("catalog"),
                    )
                    return plot, "phz-tab", "phz-catred-subtab"
                else:
                    logger.debug(
                        "CATRED click matched no point; traces: {}", list(current_catred_data.keys())
                    )

                # If we get here, the click wasn't on a CATRED point
                return self.DEFAULT_TABS

            except Exception as e:
                logger.exception(f"Error creating PHZ_PDF plot: {e}")

                return self._create_error_phz_plot(str(e)), dash.no_update, dash.no_update

    def _setup_default_subtab_callback(self):
        """No CATRED/member point selected (the p(z) panel was reset to its empty hint, e.g.
        by a render or Clear): show the Cluster data sub-tab instead of an empty p(z). Only
        from the CATRED source sub-tab: a render must not take the user off Galaxy z."""
        self.app.clientside_callback(
            f"""
            function(fig, activeTab) {{
                const meta = fig && fig.layout && fig.layout.meta;
                return meta === '{PHZ_EMPTY_META}' && activeTab === 'phz-catred-subtab'
                    ? 'phz-cluster-subtab' : window.dash_clientside.no_update;
            }}
            """,
            Output("phz-inner-tabs", "active_tab", allow_duplicate=True),
            Input("phz-pdf-plot", "figure"),
            State("phz-inner-tabs", "active_tab"),
            prevent_initial_call=True,
        )

    def _setup_galaxy_z_callback(self):
        """Galaxy z sub-tab: PHZ_MEDIAN histogram of the galaxies in the map view, with the
        selected cluster's Z_CLUSTER. Drawn in the browser (window.cvGalaxyZ.refresh, in
        ui/galaxy_z_hist.js) from the live map, which also has the current zoom and legend
        state; it writes phz-galaxy-z-plot through set_props. Only while the sub-tab shows."""
        self.app.clientside_callback(
            """
            function(activeTab, _relayout, _restyle, _figure, record, nbins, logY) {
                if (activeTab !== 'phz-galaxy-subtab' || !window.cvGalaxyZ) {
                    return window.dash_clientside.no_update;
                }
                window.cvGalaxyZ.refresh(record, nbins, !!logY);
                return Date.now();
            }
            """,
            Output("phz-galaxy-z-done", "data"),
            Input("phz-inner-tabs", "active_tab"),
            Input("cluster-plot", "relayoutData"),
            Input("cluster-plot", "restyleData"),
            Input("cluster-plot", "figure"),
            Input("selected-cluster-merged-record", "data"),
            Input("phz-galaxy-nbins-slider", "value"),
            Input("phz-galaxy-logy-switch", "value"),
        )

    def _catalog_galaxy_pz(self, clickData, figure, algorithm):
        """p(z) of a clicked galaxy catalog marker: its CATRED source found by OBJECT_ID,
        with the galaxy's spec-z. Explains instead when the catalog maps no OBJECT_ID.
        Cluster catalog markers are left alone."""
        catred_tabs = ("phz-tab", "phz-catred-subtab")
        try:
            point = clickData["points"][0]
            meta = trace_meta(figure["data"][point["curveNumber"]])
            row = point.get("customdata")
            row = row[0] if isinstance(row, list) else row
        except (KeyError, IndexError, TypeError):
            return self.DEFAULT_TABS
        catalog = (
            self.catalog_registry.catalog(meta.get("catalog_id"))
            if self.catalog_registry is not None and meta.get("catalog_id")
            else None
        )
        if catalog is not None and catalog.spec.kind == CLUSTER:
            return dash.no_update, dash.no_update, dash.no_update  # no p(z) for a cluster
        if catalog is None or row is None or not catalog.is_available():
            return self.DEFAULT_TABS
        spec, df = catalog.spec, catalog.df
        if "OBJECT_ID" not in df.columns:
            return (
                self._create_error_phz_plot(
                    f"{spec.name} has no OBJECT_ID mapped, so its galaxies can't be found in CATRED. "
                    "Use 'Load CATRED near shown catalogs' and click a marked source."
                ),
                *catred_tabs,
            )
        if self.catred_handler is None or self.data_loader is None:
            return self._create_error_phz_plot("CATRED is not available."), *catred_tabs

        galaxy = df.loc[[int(row)]]
        object_id = int(galaxy["OBJECT_ID"].iloc[0])
        result = match_by_id(galaxy, self.catred_handler, self.data_loader.load_data(algorithm))
        if result is None or len(result.display_matched_idx) == 0:
            return (
                self._create_error_phz_plot(f"OBJECT_ID {object_id} is not in the CATRED tiles around it."),
                *catred_tabs,
            )
        scatter = result.catred_scatter
        z = spec_z_values(galaxy, result.display_galaxy_idx, 1)
        logger.debug("Catalog galaxy clicked ({}): OBJECT_ID {}", spec.name, object_id)
        plot = self._create_phz_pdf_plot(
            scatter["phz_pdf"][0], scatter["ra"][0], scatter["dec"][0],
            scatter["phz_mode_1"][0], scatter["phz_median"][0],
            spec_z=z.get("spec_z", [None])[0], spec_z_err=z.get("spec_z_err", [None])[0], spec_label=spec.name,
        )
        return plot, *catred_tabs

    @staticmethod
    def _has_click_data(trace_name):
        """Traces whose points have p(z) click data: CATRED, cluster members, catalog matches."""
        return "CATRED" in trace_name or "Members" in trace_name or trace_name.startswith(MATCH_PREFIX)

    @staticmethod
    def _log_member_click(trace_name, member_data, index) -> None:
        """One INFO line for a click on a cluster member (values may be missing or NaN)."""

        def fmt(key, digits):
            try:
                return f"{float(member_data[key][index]):.{digits}f}"
            except (KeyError, IndexError, TypeError, ValueError):
                return "n/a"

        logger.info(
            f"Member clicked ({trace_name}): RA={fmt('ra', 5)}, Dec={fmt('dec', 5)}, "
            f"PHZ_MEDIAN={fmt('phz_median', 3)}, PMEM_ZP={fmt('pmem_zp', 2)}, PMEM_RS={fmt('pmem_rs', 2)}"
        )

    # Tabs shown when no cluster/CATRED/member point is selected: PHZ Analysis > Cluster data
    DEFAULT_TABS = (dash.no_update, "phz-tab", "phz-cluster-subtab")
    # The figure state does not name the clicked trace (no curveNumber or no figure)
    UNKNOWN_TRACE = "unknown"

    @classmethod
    def _clicked_trace_kind(cls, clickData, current_figure):
        """TraceType of the clicked trace (None for an unnamed or unclassified trace),
        or UNKNOWN_TRACE when the figure state cannot tell."""
        try:
            curve_number = clickData["points"][0].get("curveNumber")
            traces = (current_figure or {}).get("data", [])
        except (KeyError, IndexError, TypeError, AttributeError):
            return cls.UNKNOWN_TRACE
        if curve_number is None or not 0 <= curve_number < len(traces):
            return cls.UNKNOWN_TRACE
        return TraceRegistry.classify_trace(traces[curve_number])

    @staticmethod
    def _clicked_trace_name(clickData, current_figure):
        """Trace name of the clicked point, from the figure via curveNumber."""
        try:
            curve_number = clickData["points"][0].get("curveNumber")
            traces = (current_figure or {}).get("data", [])
            if curve_number is not None and curve_number < len(traces):
                name = traces[curve_number].get("name", "Unknown")
                return name
        except Exception as e:
            logger.warning(f"Could not retrieve trace name from figure: {e}")
        return "Unknown"

    def _catred_click_sources(self):
        """Candidate CATRED click-data dicts ({trace name: data}), in priority order."""
        handler = self.catred_handler
        if handler is not None and getattr(handler, "current_catred_data", None):
            yield "catred_handler", handler.current_catred_data
        trace_creator = getattr(self, "trace_creator", None)
        if trace_creator is not None and getattr(trace_creator, "current_catred_data", None):
            yield "trace_creator", trace_creator.current_catred_data
        if getattr(self, "current_catred_data", None):
            yield "self", self.current_catred_data
        # Written by the background render worker (a separate process)
        try:
            import diskcache as _dc
            import os as _os

            state_dir = _os.path.join(_os.path.expanduser("~"), ".cache", "clusterviz_state")
            with _dc.Cache(state_dir) as cache:
                cached = cache.get("catred_click_data")
            if cached:
                yield "diskcache", cached
        except Exception as exc:
            logger.warning(f"Could not read CATRED data from state cache: {exc}")

    def _catred_data_for_trace(self, trace_name):
        """(data dict, source label) for the source holding ``trace_name``.

        With an unknown trace name, the first non-empty source is returned, as
        before. When no source holds the trace, the first source is returned so
        the caller's "not a CATRED trace" check rejects the click.
        """
        first = (None, "none")
        for label, data in self._catred_click_sources():
            if first[0] is None:
                first = (data, label)
                if trace_name == "Unknown":
                    break
            if trace_name in data:
                return data, label
        return first

    def _create_phz_pdf_plot(
        self, phz_pdf, ra, dec, phz_mode_1, phz_median, spec_z=None, spec_z_err=None, spec_label=None
    ):
        """Create PHZ_PDF plot for a given CATRED point; ``spec_z`` (from a galaxy catalog,
        named ``spec_label``) adds a dashed line, with a band of ±``spec_z_err``."""
        try:
            # Validate PHZ_PDF data
            if not phz_pdf or len(phz_pdf) == 0:
                logger.debug("Empty PHZ_PDF data")
                return self._create_error_phz_plot("Empty PHZ_PDF data")

            # Convert to numpy array for safety
            phz_pdf_array = np.array(phz_pdf)

            # Check for NaN or infinite values
            if np.any(np.isnan(phz_pdf_array)) or np.any(np.isinf(phz_pdf_array)):
                logger.debug("PHZ_PDF contains NaN or infinite values")
                return self._create_error_phz_plot("PHZ_PDF contains invalid values")

            # The catalogue does not ship its redshift grid; PHZ_PDF is assumed to be
            # sampled uniformly on z in [0, 3]. Stated on the axis so it is never hidden.
            z_bins = np.linspace(0, 3, len(phz_pdf_array))

            phz_fig = go.Figure()
            phz_fig.add_trace(
                go.Scatter(
                    x=z_bins,
                    y=phz_pdf_array,
                    mode="lines",
                    name="p(z)",
                    line=dict(color=PLOT_ACCENT, width=2),
                    fill="tozeroy",
                    fillcolor="rgba(43, 87, 151, 0.12)",
                    hovertemplate="z = %{x:.3f}<br>p = %{y:.4f}<extra></extra>",
                )
            )
            # Mode and median differ by line style and label, not colour alone
            for value, label, dash in (
                (phz_mode_1, "Mode", "solid"),
                (phz_median, "Median", "dot"),
            ):
                phz_fig.add_trace(
                    go.Scatter(
                        x=[value, value],
                        y=[0, float(np.nanmax(phz_pdf_array)) if len(phz_pdf_array) else 1],
                        mode="lines",
                        name=f"{label} z = {value:.3f}",
                        line=dict(color=PLOT_INK, width=1.5, dash=dash),
                        hoverinfo="skip",
                    )
                )
            if spec_z is not None and np.isfinite(spec_z):
                y_top = float(np.nanmax(phz_pdf_array)) if len(phz_pdf_array) else 1
                label = f"{spec_label} spec-z" if spec_label else "Spec-z"
                if spec_z_err is not None and np.isfinite(spec_z_err) and spec_z_err > 0:
                    phz_fig.add_vrect(
                        x0=spec_z - spec_z_err, x1=spec_z + spec_z_err,
                        fillcolor=SPEC_Z_COLOR, opacity=0.15, line_width=0, layer="below",
                    )
                    label += f" = {spec_z:.4f} ± {spec_z_err:.4f}"
                else:
                    label += f" = {spec_z:.4f}"
                phz_fig.add_trace(
                    go.Scatter(
                        x=[spec_z, spec_z],
                        y=[0, y_top],
                        mode="lines",
                        name=label,
                        line=dict(color=SPEC_Z_COLOR, width=2, dash="dash"),
                        hoverinfo="skip",
                    )
                )

            phz_fig.update_layout(
                **{**PLOT_LAYOUT, "margin": dict(l=48, r=16, t=64, b=96)},
                title=dict(
                    text=(
                        "Redshift probability"
                        f"<br><span style='font-size:11px;color:{PLOT_MUTED}'>"
                        f"RA {ra:.5f}°, Dec {dec:.5f}°</span>"
                    ),
                    x=0, xanchor="left", y=0.98, yanchor="top",
                    font=dict(size=13),
                ),
                xaxis_title=f"Redshift z (grid assumed 0–3, {len(phz_pdf_array)} bins)",
                yaxis_title="Probability density",
                showlegend=True,
                # Legend under the axis title so it never collides with the title or toolbar
                legend=dict(orientation="h", yanchor="top", y=-0.2, xanchor="left", x=0, font=dict(size=11)),
                hovermode="x unified",
            )

            logger.debug("PHZ_PDF plot for point at RA {:.6f}, Dec {:.6f}", ra, dec)
            return phz_fig

        except Exception as e:
            logger.exception(f"Error in _create_phz_pdf_plot: {e}")
            return self._create_error_phz_plot(f"Error creating plot: {str(e)}")

    def _create_error_phz_plot(self, error_message):
        """p(z) plot placeholder explaining why the PDF could not be shown"""
        error_fig = go.Figure()
        error_fig.update_layout(
            **{**PLOT_LAYOUT, "xaxis": dict(visible=False), "yaxis": dict(visible=False)},
            annotations=[
                dict(
                    text="Couldn't show this source's redshift probability."
                    f"<br><span style='font-size:11px;color:{PLOT_MUTED}'>{error_message}</span>",
                    xref="paper", yref="paper", x=0.5, y=0.5,
                    xanchor="center", yanchor="middle", showarrow=False,
                    font=dict(size=13, color=PLOT_INK),
                )
            ],
        )
        return error_fig

    # ------------------------------------------------------------------
    # Cluster Data sub-tab
    # ------------------------------------------------------------------

    @staticmethod
    def _view_bounds(view_store):
        """(ra_min, ra_max, dec_min, dec_max) of the map area on screen, from
        view-bounds-store; None when no zoom window is known (whole catalog shown)."""
        view = (view_store or {}).get("view") if isinstance(view_store, dict) else None
        if not isinstance(view, (list, tuple)) or len(view) != 4:
            return None
        try:
            ra0, ra1, dec0, dec1 = (float(v) for v in view)
        except (TypeError, ValueError):
            return None
        return min(ra0, ra1), max(ra0, ra1), min(dec0, dec1), max(dec0, dec1)

    @staticmethod
    def _cluster_data_key(view, algorithm, snr_pzwav, snr_amico, redshift, n_bins,
                          upload_contents, upload_filename, rendered_meta):
        """Everything the Cluster data plots depend on; equal keys draw equal plots."""
        meta = rendered_meta if isinstance(rendered_meta, dict) else {}
        as_tuple = lambda v: tuple(v) if isinstance(v, (list, tuple)) else v  # noqa: E731
        return (
            tuple(round(v, 6) for v in view) if view else None,
            algorithm, as_tuple(snr_pzwav), as_tuple(snr_amico), as_tuple(redshift), n_bins,
            upload_filename, len(upload_contents or ""),
            meta.get("rendered_at"), meta.get("algorithm"),
        )

    def _setup_cluster_data_callback(self):
        """Setup callback to populate Cluster Data sub-tab plots from the merged catalog."""

        @self.app.callback(
            [
                Output("phz-cluster-z-dist-plot", "figure"),
                Output("phz-cluster-snr-z-plot", "figure"),
            ],
            [
                Input("phz-inner-tabs", "active_tab"),
                Input("phz-cluster-refresh-btn", "n_clicks"),
                Input("phz-cluster-nbins-slider", "value"),
                # New render or applied filters: refresh while the sub-tab is on screen
                Input("rendered-meta-store", "data"),
            ],
            [
                # The map area on screen, kept up to date by the viewport tracker. The
                # figure's own layout ranges are not: zoom and pan never write them back
                State("view-bounds-store", "data"),
                State("algorithm-dropdown", "value"),
                State("snr-range-slider-pzwav", "value"),
                State("snr-range-slider-amico", "value"),
                State("redshift-range-slider", "value"),
                State("idcluster-upload", "contents"),
                State("idcluster-upload", "filename"),
            ],
            prevent_initial_call=True,
        )
        def update_cluster_data_plots(
            active_tab, _refresh_clicks, n_bins, rendered_meta,
            view_store, algorithm,
            snr_range_pzwav, snr_range_amico, redshift_range,
            idcluster_upload_contents, idcluster_upload_filename,
        ):
            # Allow trigger from sub-tab switch, refresh button, or bins slider
            ctx = dash.callback_context
            triggered_id = ctx.triggered[0]["prop_id"].split(".")[0] if ctx.triggered else None
            if triggered_id in ("phz-inner-tabs", "rendered-meta-store") and active_tab != "phz-cluster-subtab":
                return dash.no_update, dash.no_update

            # A render or an options change fires this twice (the store and the sub-tab
            # switch from the reset p(z) plot), and map clicks re-select the sub-tab: redraw
            # only when something the plots show has changed. Refresh always redraws.
            view = self._view_bounds(view_store)
            key = self._cluster_data_key(
                view, algorithm, snr_range_pzwav, snr_range_amico, redshift_range, n_bins,
                idcluster_upload_contents, idcluster_upload_filename, rendered_meta,
            )
            if triggered_id != "phz-cluster-refresh-btn" and key == getattr(self, "_cluster_data_key_last", None):
                return dash.no_update, dash.no_update
            self._cluster_data_key_last = key

            n_bins = int(n_bins) if n_bins else 40

            if self.data_loader is None:
                msg = "Data loader not available"
                return self._create_empty_cluster_plot(msg), self._create_empty_cluster_plot(msg)

            try:
                alg = algorithm or "BOTH"
                data = self.data_loader.load_data(alg)
                if data is None:
                    msg = "No data loaded — render the main plot first"
                    return (
                        self._create_empty_cluster_plot(msg),
                        self._create_empty_cluster_plot(msg),
                    )

                merged = data.get("data_detcluster_mergedcat")
                if merged is None or len(merged) == 0:
                    msg = "No merged catalog available"
                    return (
                        self._create_empty_cluster_plot(msg),
                        self._create_empty_cluster_plot(msg),
                    )

                import numpy as np  # ensure available inside closure

                # ---- Algorithm filter ----
                has_det_code = "DET_CODE_NB" in merged.dtype.names
                if alg == "PZWAV":
                    mask_alg = (merged["DET_CODE_NB"] == 2) if has_det_code else np.ones(len(merged), dtype=bool)
                elif alg == "AMICO":
                    mask_alg = (merged["DET_CODE_NB"] == 1) if has_det_code else np.ones(len(merged), dtype=bool)
                else:  # BOTH
                    mask_alg = np.ones(len(merged), dtype=bool)

                filtered = merged[mask_alg]

                # ---- Optional ID_UNIQUE_CLUSTER filter (uploaded list) ----
                idcluster_list = None
                if idcluster_upload_contents and idcluster_upload_filename:
                    try:
                        idcluster_list = get_idclusters_array(
                            idcluster_upload_contents, idcluster_upload_filename
                        )
                    except Exception as exc:
                        logger.warning(f"Cluster data: ID upload parse skipped: {exc}")

                if idcluster_list is not None and len(idcluster_list) > 0:
                    if "ID_UNIQUE_CLUSTER" in filtered.dtype.names:
                        filtered = filtered[
                            np.isin(filtered["ID_UNIQUE_CLUSTER"], np.asarray(idcluster_list))
                        ]
                        logger.debug(f"Cluster data: ID filter applied, {len(filtered)} clusters remain")
                    else:
                        logger.warning("Cluster data: ID filter skipped, ID_UNIQUE_CLUSTER not present")

                # ---- Viewport filter ----
                if view is not None:
                    ra_min, ra_max, dec_min, dec_max = view
                    in_vp = (
                        (filtered["RIGHT_ASCENSION_CLUSTER"] >= ra_min)
                        & (filtered["RIGHT_ASCENSION_CLUSTER"] <= ra_max)
                        & (filtered["DECLINATION_CLUSTER"] >= dec_min)
                        & (filtered["DECLINATION_CLUSTER"] <= dec_max)
                    )
                    viewport_data = filtered[in_vp]
                    viewport_label = (
                        f"RA [{ra_min:.2f}, {ra_max:.2f}], "
                        f"Dec [{dec_min:.2f}, {dec_max:.2f}]"
                    )
                    logger.debug(
                        f"Cluster data: {len(viewport_data)}/{len(filtered)} clusters in {viewport_label}"
                    )
                else:
                    # No zoom window (whole catalog shown, or zoom reset)
                    viewport_data = filtered
                    viewport_label = "full sky"
                    logger.debug(f"Cluster data: all {len(filtered)} clusters (no viewport)")

                if len(viewport_data) == 0:
                    msg = "No clusters in current viewport"
                    return (
                        self._create_empty_cluster_plot(msg),
                        self._create_empty_cluster_plot(msg),
                    )

                # ---- SNR filter ----
                has_det_code_vp = "DET_CODE_NB" in viewport_data.dtype.names
                snr_pzwav_lower = snr_range_pzwav[0] if snr_range_pzwav else None
                snr_pzwav_upper = snr_range_pzwav[1] if snr_range_pzwav else None
                snr_amico_lower = snr_range_amico[0] if snr_range_amico else None
                snr_amico_upper = snr_range_amico[1] if snr_range_amico else None

                snr_mask = np.ones(len(viewport_data), dtype=bool)
                if has_det_code_vp:
                    pzwav_rows = viewport_data["DET_CODE_NB"] == 2
                    amico_rows = viewport_data["DET_CODE_NB"] == 1
                    if snr_pzwav_lower is not None:
                        snr_mask &= ~pzwav_rows | (viewport_data["SNR_CLUSTER"] >= snr_pzwav_lower)
                    if snr_pzwav_upper is not None:
                        snr_mask &= ~pzwav_rows | (viewport_data["SNR_CLUSTER"] <= snr_pzwav_upper)
                    if snr_amico_lower is not None:
                        snr_mask &= ~amico_rows | (viewport_data["SNR_CLUSTER"] >= snr_amico_lower)
                    if snr_amico_upper is not None:
                        snr_mask &= ~amico_rows | (viewport_data["SNR_CLUSTER"] <= snr_amico_upper)
                else:
                    # No DET_CODE_NB — apply pzwav range as generic SNR filter
                    snr_lower = snr_pzwav_lower if snr_pzwav_lower is not None else snr_amico_lower
                    snr_upper = snr_pzwav_upper if snr_pzwav_upper is not None else snr_amico_upper
                    if snr_lower is not None:
                        snr_mask &= viewport_data["SNR_CLUSTER"] >= snr_lower
                    if snr_upper is not None:
                        snr_mask &= viewport_data["SNR_CLUSTER"] <= snr_upper
                viewport_data = viewport_data[snr_mask]

                # ---- Redshift filter ----
                z_lower = redshift_range[0] if redshift_range else None
                z_upper = redshift_range[1] if redshift_range else None
                z_mask = np.ones(len(viewport_data), dtype=bool)
                if z_lower is not None:
                    z_mask &= viewport_data["Z_CLUSTER"] >= z_lower
                if z_upper is not None:
                    z_mask &= viewport_data["Z_CLUSTER"] <= z_upper
                viewport_data = viewport_data[z_mask]

                if len(viewport_data) == 0:
                    msg = "No clusters after SNR/redshift filtering"
                    return (
                        self._create_empty_cluster_plot(msg),
                        self._create_empty_cluster_plot(msg),
                    )

                # ---- Build per-algorithm series ----
                # Each series: (label, z_vals, snr_vals, hist_color, kde_color)
                _ALG_COLORS = {
                    "PZWAV": ("steelblue", "dodgerblue"),
                    "AMICO": ("tomato",    "crimson"),
                }

                if alg == "BOTH":
                    series = []
                    z_all   = np.array(viewport_data["Z_CLUSTER"],   dtype=float)
                    snr_all = np.array(viewport_data["SNR_CLUSTER"],  dtype=float)
                    if has_det_code_vp:
                        det_codes = np.array(viewport_data["DET_CODE_NB"])
                        for code, label in [(2, "PZWAV"), (1, "AMICO")]:
                            mask = det_codes == code
                            z_s, snr_s = z_all[mask], snr_all[mask]
                            valid = np.isfinite(z_s)
                            z_s, snr_s = z_s[valid], snr_s[valid]
                            hc, kc = _ALG_COLORS[label]
                            series.append((label, z_s, snr_s, hc, kc))
                    else:
                        # DET_CODE_NB absent (stale cache) — treat as single combined series
                        valid = np.isfinite(z_all)
                        series.append(("PZWAV + AMICO", z_all[valid], snr_all[valid], "steelblue", "dodgerblue"))                
                else:
                    z_vals   = np.array(viewport_data["Z_CLUSTER"],   dtype=float)
                    snr_vals = np.array(viewport_data["SNR_CLUSTER"],  dtype=float)
                    valid    = np.isfinite(z_vals)
                    z_vals, snr_vals = z_vals[valid], snr_vals[valid]
                    hc, kc = _ALG_COLORS.get(alg, ("steelblue", "dodgerblue"))
                    series = [(alg, z_vals, snr_vals, hc, kc)]

                n_clusters = sum(len(s[1]) for s in series)
                alg_label = alg if alg != "BOTH" else "PZWAV + AMICO"

                # ---- Z distribution figure (histogram + KDE) ----
                z_fig = self._create_z_distribution_plot(
                    series, n_clusters, alg_label, viewport_label, n_bins
                )

                # ---- SNR vs Z scatter figure ----
                snr_fig = self._create_snr_z_scatter(
                    series, n_clusters, alg_label, viewport_label
                )

                return z_fig, snr_fig

            except Exception as exc:
                logger.exception(f"Cluster data plots failed: {exc}")
                msg = str(exc)
                return (
                    self._create_empty_cluster_plot(f"Error: {msg}"),
                    self._create_empty_cluster_plot(f"Error: {msg}"),
                )

    def _create_z_distribution_plot(self, series, n_clusters, alg_label, viewport_label, n_bins=40):
        """Create Z_CLUSTER histogram + KDE overlay figure.

        Parameters
        ----------
        series : list of (label, z_vals, snr_vals, hist_color, kde_color)
        """
        fig = go.Figure()

        for label, z_vals, _snr, hist_color, kde_color in series:
            if len(z_vals) == 0:
                continue

            fig.add_trace(
                go.Histogram(
                    x=z_vals,
                    nbinsx=n_bins,
                    name=f"{label}",
                    marker_color=hist_color,
                    opacity=0.55,
                    histnorm="probability density",
                    showlegend=True,
                )
            )

            try:
                from scipy.stats import gaussian_kde

                if len(z_vals) >= 3:
                    kde = gaussian_kde(z_vals)
                    z_grid = np.linspace(z_vals.min(), z_vals.max(), 300)
                    fig.add_trace(
                        go.Scatter(
                            x=z_grid,
                            y=kde(z_grid),
                            mode="lines",
                            name=f"{label} KDE",
                            line=dict(color=kde_color, width=2),
                            showlegend=True,
                        )
                    )
            except ImportError:
                pass

        fig.update_layout(
            title=dict(
                text=f"Z_CLUSTER distribution — {alg_label} ({n_clusters} clusters, {viewport_label})",
                font=dict(size=12),
            ),
            xaxis_title="Redshift z (Z_CLUSTER)",
            yaxis_title="Probability density",
            margin=dict(l=40, r=15, t=45, b=40),
            legend=dict(font=dict(size=10), orientation="h", y=1.12),
            hovermode="x unified",
            barmode="overlay",
            **PLOT_BASE,
        )
        return fig

    def _create_snr_z_scatter(self, series, n_clusters, alg_label, viewport_label):
        """Create SNR_CLUSTER vs Z_CLUSTER scatter figure.

        Parameters
        ----------
        series : list of (label, z_vals, snr_vals, hist_color, kde_color)
        """
        fig = go.Figure()

        for label, z_vals, snr_vals, hist_color, _kc in series:
            if len(z_vals) == 0:
                continue
            fig.add_trace(
                go.Scattergl(
                    x=z_vals,
                    y=snr_vals,
                    mode="markers",
                    name=label,
                    marker=dict(
                        size=5,
                        color=hist_color,
                        opacity=0.7,
                    ),
                    text=[
                        f"{label}<br>Z: {z:.3f}<br>SNR: {s:.2f}"
                        for z, s in zip(z_vals, snr_vals)
                    ],
                    hovertemplate="%{text}<extra></extra>",
                )
            )

        fig.update_layout(
            title=dict(
                text=f"SNR vs Z — {alg_label} ({n_clusters} clusters, {viewport_label})",
                font=dict(size=12),
            ),
            xaxis_title="Redshift z (Z_CLUSTER)",
            yaxis_title="Signal-to-noise (SNR_CLUSTER)",
            margin=dict(l=40, r=15, t=45, b=40),
            legend=dict(font=dict(size=10), orientation="h", y=1.12),
            hovermode="closest",
            **PLOT_BASE,
        )
        return fig

    def _create_empty_cluster_plot(self, message="No data available"):
        """Create a placeholder figure with an informational message."""
        fig = go.Figure()
        fig.update_layout(
            margin=dict(l=20, r=20, t=30, b=20),
            annotations=[
                dict(
                    text=message,
                    xref="paper",
                    yref="paper",
                    x=0.5,
                    y=0.5,
                    xanchor="center",
                    yanchor="middle",
                    showarrow=False,
                    font=dict(size=12, color=PLOT_MUTED),
                )
            ],
            xaxis=dict(visible=False),
            yaxis=dict(visible=False),
            **PLOT_BASE,
        )
        return fig
