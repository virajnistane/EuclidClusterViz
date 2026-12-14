"""
UI callbacks for cluster visualization
"""

import json
import os
from pathlib import Path
import glob
from dash import Input, Output, State, html, dash, ALL, callback_context

from cluster_visualization.ui.data_controls import ALADIN_SURVEY_OPTIONS, COLOR_HIPS_OPTION
from cluster_visualization.ui.sidebar_sections import MATCHING_NEEDS_BOTH_HINT, MATCHING_READY_HINT
from cluster_visualization.ui.tour_steps import EXTRA_TOURS, SECTION_ORDER, TOUR_STEPS
import dash_bootstrap_components as dbc
import base64
import csv
import io
from loguru import logger

from cluster_visualization.utils.hips_routes import hips_url
from cluster_visualization.utils.log import LEVELS, current_level, setup_logging

try:
    from cluster_visualization.callbacks.utils import get_idclusters_array
except ImportError:
    logger.warning("Could not import get_idclusters_array from utils. ID cluster upload functionality may be affected.")

class UICallbacks:
    """Handles UI-related callbacks"""

    DEFAULT_CLTILE_INFO_HELP_TEXT = "Color clusters by tile; show MER tile polygons"
    DEFAULT_UNMERGED_HELP_TEXT = "Clusters in individual tiles but absent from merged catalog"
    NO_INDIVIDUAL_CLTILE_DATA_MESSAGE = "No individual CL-tile data available"

    # Range slider id -> id of its selected-range readout
    RANGE_SLIDER_READOUTS = {
        "snr-range-slider-pzwav": "snr-range-display-pzwav",
        "snr-range-slider-amico": "snr-range-display-amico",
        "redshift-range-slider": "redshift-range-display",
        "richness-range-slider-zp": "richness-range-display-zp",
        "richness-range-slider-rs": "richness-range-display-rs",
    }
    # Every button that triggers the main render (which reads all filter states)
    RENDER_TRIGGER_BUTTONS = ["render-button", "apply-filters-button"]
    # Filter states compared against the last render, grouped by the filter they belong to
    FILTER_STATE_GROUPS = {
        "Redshift": ["redshift-range-slider", "redshift-include-missing"],
        "SNR": [
            "snr-range-slider-pzwav",
            "snr-include-missing-pzwav",
            "snr-range-slider-amico",
            "snr-include-missing-amico",
        ],
        "Richness": [
            "richness-mode-radio",
            "richness-range-slider-zp",
            "richness-include-missing-zp",
            "flag-quality-zp-checklist",
            "richness-range-slider-rs",
            "richness-include-missing-rs",
            "flag-quality-rs-checklist",
        ],
        "External catalogs": ["catalog-filter-dropdown", "catalog-filter-mode"],
        "Matched clusters": ["matching-clusters-switch"],
    }
    # Sidebar section id prefix -> starts open
    SIDEBAR_SECTIONS = {
        "clusters-settings": True,
        "filters-settings": True,
        "mask-controls": False,
        "galaxy-catalogs": False,
        "image-controls": False,
        "display-options": False,
        "app-config": False,
    }

    def __init__(self, app, config=None, data_loader=None):
        """
        Initialize UI callbacks.

        Args:
            app: Dash application instance
            config: Configuration object (optional)
            data_loader: DataLoader instance (optional)
        """
        self.app = app
        self.config = config
        self.data_loader = data_loader
        self.setup_callbacks()

    def setup_callbacks(self):
        """Setup all UI-related callbacks"""
        self._setup_button_text_callbacks()
        self._setup_button_state_callbacks()
        self._setup_range_readout_callbacks()
        self._setup_catred_visibility_callback()
        self._setup_catred_render_color_callback()
        self._setup_catred_box_color_callback()
        self._setup_members_color_callback()
        self._setup_collapsible_callbacks()
        self._setup_config_display_callback()
        self._setup_log_level_callback()
        self._setup_file_configuration_callback()
        self._setup_file_browser_callbacks()
        self._setup_view_mode_callbacks()
        self._setup_status_toast_dismiss_callback()
        self._setup_getting_started_callback()
        self._setup_tutorial_tour_callback()

    def _setup_range_readout_callbacks(self):
        """Selected-range readouts, number inputs and "not applied" state for range sliders"""
        sliders = list(self.RANGE_SLIDER_READOUTS)

        state_ids = [i for ids in self.FILTER_STATE_GROUPS.values() for i in ids]
        # Snapshot every filter state (and the ID list) each time a render runs
        self.app.clientside_callback(
            """
            function() {
                const ids = %s;
                // Arguments: button n_clicks, then filter values, then upload contents + filename
                const args = Array.from(arguments);
                const n = ids.length;
                const values = args.slice(args.length - n - 2, args.length - 2);
                const applied = {};
                ids.forEach((id, i) => { applied[id] = values[i]; });
                const contents = args[args.length - 2];
                const filename = args[args.length - 1];
                applied['idcluster-upload'] = contents ? filename + ':' + contents.length : null;
                return applied;
            }
            """
            % state_ids,
            Output("applied-filters-store", "data"),
            [Input(button_id, "n_clicks") for button_id in self.RENDER_TRIGGER_BUTTONS],
            [State(i, "value") for i in state_ids]
            + [State("idcluster-upload", "contents"), State("idcluster-upload", "filename")],
            prevent_initial_call=True,
        )

        # Apply bar: which filters differ from the last render
        self.app.clientside_callback(
            """
            function() {
                const groups = %s;
                const args = Array.from(arguments);
                const applied = args[args.length - 1];
                const filename = args[args.length - 2];
                const contents = args[args.length - 3];
                if (!applied) {
                    return [true, 'secondary', true, 'Render once to enable filters'];
                }
                const current = {};
                let k = 0;
                Object.values(groups).forEach(ids => ids.forEach(id => { current[id] = args[k++]; }));
                current['idcluster-upload'] = contents ? filename + ':' + contents.length : null;
                // Checklist and dropdown order follows click order, so compare arrays sorted
                const norm = v => Array.isArray(v) ? [...v].sort((x, y) => (x > y) - (x < y)) : v;
                const same = (a, b) => JSON.stringify(norm(a)) === JSON.stringify(norm(b));
                const changed = Object.keys(groups).filter(
                    name => groups[name].some(id => !same(current[id], applied[id]))
                );
                if (!same(current['idcluster-upload'], applied['idcluster-upload'])) {
                    changed.push('Cluster-ID list');
                }
                if (!changed.length) {
                    return [true, 'secondary', true, 'Plot matches these filters'];
                }
                return [false, 'primary', false, 'Changed: ' + changed.join(', ')];
            }
            """
            % self.FILTER_STATE_GROUPS,
            [
                Output("apply-filters-button", "disabled"),
                Output("apply-filters-button", "color"),
                Output("apply-filters-button", "outline"),
                Output("apply-filters-status", "children"),
            ],
            [Input(i, "value") for i in state_ids]
            + [
                Input("idcluster-upload", "contents"),
                Input("idcluster-upload", "filename"),
                Input("applied-filters-store", "data"),
            ],
        )

        # "Not applied" tag next to each non-slider filter control (sliders use their readout)
        tagged = [i for i in state_ids if i not in self.RANGE_SLIDER_READOUTS]
        self.app.clientside_callback(
            """
            function() {
                const ids = %s;
                const args = Array.from(arguments);
                const applied = args[args.length - 1];
                const filename = args[args.length - 2];
                const contents = args[args.length - 3];
                const hide = {display: 'none'}, show = {display: 'inline-block'};
                const keys = ids.concat(['idcluster-upload']);
                if (!applied) { return keys.map(() => hide); }
                const current = {};
                ids.forEach((id, i) => { current[id] = args[i]; });
                current['idcluster-upload'] = contents ? filename + ':' + contents.length : null;
                const norm = v => Array.isArray(v) ? [...v].sort((x, y) => (x > y) - (x < y)) : v;
                const same = (a, b) => JSON.stringify(norm(a)) === JSON.stringify(norm(b));
                return keys.map(id => same(current[id], applied[id]) ? hide : show);
            }
            """
            % tagged,
            [Output(f"{i}-pending", "style") for i in tagged + ["idcluster-upload"]],
            [Input(i, "value") for i in tagged]
            + [
                Input("idcluster-upload", "contents"),
                Input("idcluster-upload", "filename"),
                Input("applied-filters-store", "data"),
            ],
        )

        # Render button: a Re-render with the algorithm already on screen only needs the
        # cluster traces rebuilt (incremental patch); first render, algorithm changes and
        # renders after a configuration change run the full background render.
        self.app.clientside_callback(
            """
            function(n, algorithm, rendered, traceIndex, fullCount, patchCount) {
                var NO = window.dash_clientside.no_update;
                if (!n) { return [NO, NO]; }
                var canPatch = !!(rendered && rendered.algorithm === algorithm &&
                                  traceIndex && traceIndex.n > 0);
                return canPatch ? [NO, (patchCount || 0) + 1] : [(fullCount || 0) + 1, NO];
            }
            """,
            [Output("render-full-request", "data"), Output("render-patch-request", "data")],
            Input("render-button", "n_clicks"),
            [
                State("algorithm-dropdown", "value"),
                State("rendered-meta-store", "data"),
                State("cluster-trace-index-store", "data"),
                State("render-full-request", "data"),
                State("render-patch-request", "data"),
            ],
            prevent_initial_call=True,
        )

        # Viewport culling (big catalogs only). The browser tracks the zoom window and the
        # window the server last sent ("sent"); the server extends it by VIEW_MARGIN on each
        # side. A request goes out only when the view leaves that coverage, so pans and
        # zoom-outs inside it cost nothing and zoom-in never needs one.
        # One request is in flight at a time. Moves made meanwhile are held as "want" and
        # served when the server's answer arrives (viewport-ack changes), so gestures queue
        # instead of racing. viewport-busy shows a thin bar while a request is pending.
        viewport_helpers = """
        // Stop waiting for an answer after this long; the watchdog then retries. Marker
        // patches on large catalogs take several seconds, so keep this well above that.
        var PENDING_TIMEOUT_MS = 20000;
        var MAX_RETRIES = 2;
        // Margin the server actually used (it shrinks it to fit the point budget)
        var VIEW_MARGIN = (traceIndex && traceIndex.cull_margin != null) ? traceIndex.cull_margin : 0;
        // A density grid is on screen: zooming in to half the sent span or less may now
        // fit the point budget, so ask for markers
        var DENSITY = !!(traceIndex && traceIndex.density);
        var REQUEST_AHEAD = 0.5;  // fraction of the margin used up before the next request

        function axisRange(rel, name, fallback) {
            var r = rel[name + '.range'];
            if (!r && (name + '.range[0]') in rel) {
                r = [rel[name + '.range[0]'], rel[name + '.range[1]']];
            }
            if (!r) { return fallback; }
            return [Math.min(r[0], r[1]), Math.max(r[0], r[1])];
        }

        function needsRequest(view, sent) {
            if (!view) { return !!sent; }
            if (!sent) { return true; }
            var sw = sent[1] - sent[0], sh = sent[3] - sent[2];
            // Density grid on screen: ask for markers once the view probably holds no more
            // than the density threshold, estimated from the count the server saw for the
            // sent view and the area ratio. Zooming in on markers never needs data.
            if (DENSITY) {
                var vc = traceIndex && traceIndex.view_count, thr = traceIndex && traceIndex.density_threshold;
                if (vc != null && thr) {
                    var areaRatio = ((view[1] - view[0]) * (view[3] - view[2])) / ((sw * sh) || 1e-9);
                    if (vc * areaRatio <= thr) { return true; }
                } else if ((view[1] - view[0]) <= sw / 2) {
                    return true;
                }
            }
            // Request ahead: ask once the view is halfway into the margin, so the new
            // clusters arrive while the screen is still covered by the old ones
            var lead = VIEW_MARGIN * REQUEST_AHEAD;
            var inside = view[0] >= sent[0] - lead * sw && view[1] <= sent[1] + lead * sw &&
                         view[2] >= sent[2] - lead * sh && view[3] <= sent[3] + lead * sh;
            return !inside;
        }

        function busyStyle(on) { return {display: on ? 'block' : 'none'}; }

        // One line per decision to tmp/browser_debug.log (server /log endpoint)
        function logDecision(what, view, sent) {
            try {
                var r = function(b) { return b ? b.map(function(v) { return +(+v).toFixed(3); }).join(',') : 'all'; };
                var msg = 'viewport ' + what + ' view=[' + r(view) + '] sent=[' + r(sent) + '] margin=' +
                          VIEW_MARGIN + (DENSITY ? ' density(view_count=' + (traceIndex && traceIndex.view_count) + ')' : '');
                if (navigator.sendBeacon) { navigator.sendBeacon('/log', msg); }
            } catch (e) {}
        }

        // Diagnostics: network timing of large callback responses (once per page)
        var BIG_RESPONSE = 50000;
        function isBigCallbackResponse(e) {
            return e.name.indexOf('_dash-update-component') >= 0 &&
                   (e.encodedBodySize || e.transferSize || 0) >= BIG_RESPONSE;
        }
        if (!window.__cvNetLog && typeof PerformanceObserver !== 'undefined') {
            window.__cvNetLog = true;
            try {
                new PerformanceObserver(function(list) {
                    list.getEntries().forEach(function(e) {
                        if (!isBigCallbackResponse(e)) { return; }
                        window.__cvLastBig = e;
                        if (!navigator.sendBeacon) { return; }
                        navigator.sendBeacon('/log', 'net size=' + (e.encodedBodySize || e.transferSize) +
                            'B wait=' + Math.round(e.responseStart - e.requestStart) +
                            'ms download=' + Math.round(e.responseEnd - e.responseStart) +
                            'ms total=' + Math.round(e.responseEnd - e.startTime) + 'ms');
                    });
                    // The browser stops recording after ~250 entries (beacons included)
                    if (performance.getEntriesByType('resource').length > 200) {
                        performance.clearResourceTimings();
                    }
                }).observe({type: 'resource'});
            } catch (e) {}
        }
        // Time from the last large response arriving to now (Dash + Plotly applying it)
        function applyNote() {
            try {
                var last = window.__cvLastBig || null;
                performance.getEntriesByType('resource').forEach(function(e) {
                    if (isBigCallbackResponse(e) && (!last || e.responseEnd > last.responseEnd)) { last = e; }
                });
                if (!last) { return ''; }
                return ' apply=' + Math.round(performance.now() - last.responseEnd) + 'ms';
            } catch (e) { return ''; }
        }
        """

        viewport_relayout_js = (
            "function(relayout, store, count, rendered, traceIndex, viewMode) {\n"
            "    var NO = window.dash_clientside.no_update;\n"
            "    if (!relayout) { return [NO, NO, NO, NO]; }\n"
            # The zoom-out that hands the map over to the globe settles after the switch:
            # nobody sees the map then, and the globe -> map handoff asks for its own area
            "    if (viewMode === 'globe') { return [NO, NO, NO, NO]; }\n"
            + viewport_helpers
            + """
            var autorange = !!(relayout['xaxis.autorange'] || relayout['yaxis.autorange']);
            var touched = ('xaxis.range' in relayout) || ('xaxis.range[0]' in relayout) ||
                          ('yaxis.range' in relayout) || ('yaxis.range[0]' in relayout);
            if (!autorange && !touched) { return [NO, NO, NO, NO]; }  // legend, dragmode, ...
            var st = store || {};
            var view = null;
            if (!autorange) {
                // relayoutData only lists the axes changed by this event: with a locked
                // aspect ratio Plotly often reports RA alone and moves Dec itself. Read the
                // ranges actually on screen from the plot; relayoutData is the fallback.
                var gd = document.querySelector('#cluster-plot .js-plotly-plot');
                var fl = gd && gd._fullLayout;
                var x = null, y = null;
                if (fl && fl.xaxis && fl.yaxis && fl.xaxis.range && fl.yaxis.range) {
                    x = [Math.min(fl.xaxis.range[0], fl.xaxis.range[1]), Math.max(fl.xaxis.range[0], fl.xaxis.range[1])];
                    y = [Math.min(fl.yaxis.range[0], fl.yaxis.range[1]), Math.max(fl.yaxis.range[0], fl.yaxis.range[1])];
                } else {
                    var prev = st.view || [null, null, null, null];
                    x = axisRange(relayout, 'xaxis', [prev[0], prev[1]]);
                    y = axisRange(relayout, 'yaxis', [prev[2], prev[3]]);
                }
                if (!x || !y || x[0] == null || y[0] == null || !isFinite(x[0]) || !isFinite(y[0])) {
                    return [NO, NO, NO, NO];
                }
                view = [x[0], x[1], y[0], y[1]];
            }
            // After a zoom reset the view is "everything" (null), not the last zoom window
            var latest = autorange ? null : view;
            var sent = st.sent || null;
            var pending = !!st.pending && (Date.now() - (st.pendingAt || 0)) < PENDING_TIMEOUT_MS;
            if (!(rendered && rendered.cull)) {
                return [{view: latest, sent: latest, pending: false, pendingAt: 0, want: null, retries: 0},
                        NO, busyStyle(false), true];
            }
            if (!needsRequest(latest, sent)) {
                logDecision('covered', latest, sent);
                return [{view: latest, sent: sent, pending: pending,
                         pendingAt: pending ? st.pendingAt : 0, want: null, retries: st.retries || 0},
                        NO, busyStyle(pending), !pending];
            }
            if (pending) {
                // Patch still in flight: remember where the user is; it is served on arrival
                // (or by the watchdog if the answer never comes)
                logDecision('held (request in flight)', latest, sent);
                return [{view: latest, sent: sent, pending: true, pendingAt: st.pendingAt, want: latest,
                         retries: st.retries || 0},
                        NO, busyStyle(true), false];
            }
            logDecision('REQUEST #' + ((count || 0) + 1), latest, sent);
            return [{view: latest, sent: latest, pending: true, pendingAt: Date.now(), want: null, retries: 0},
                    (count || 0) + 1, busyStyle(true), false];
        }
        """
        )

        viewport_index_js = (
            "function(ack, store, count, rendered, figure) {\n"
            "    var NO = window.dash_clientside.no_update;\n"
            # Culling info of the answer that just landed, straight from the figure (the
            # trace-index store may not be recomputed yet)
            "    var traceIndex = {cull_margin: null, density: false, view_count: null, density_threshold: null};\n"
            "    ((figure && figure.data) || []).forEach(function(t) {\n"
            "        var m = t && t.meta;\n"
            "        if (m && typeof m === 'object' && 'cull_margin' in m) {\n"
            "            if (m.cull_margin != null) { traceIndex.cull_margin = m.cull_margin; }\n"
            "            if (m.density) { traceIndex.density = true; traceIndex.view_count = m.view_count;\n"
            "                             traceIndex.density_threshold = m.density_threshold; }\n"
            "        }\n"
            "    });\n"
            + viewport_helpers
            + """
            var st = store || {};
            if (!st.pending) { return [NO, NO, busyStyle(false), true]; }
            // Only the answer to the request we are waiting for ends it. Apply / Re-render
            // runs ack with id null; answers to superseded (retried) requests carry an old id.
            var ackId = (ack && typeof ack === 'object') ? ack.id : null;
            if (ackId == null || ackId !== count) {
                return [NO, NO, NO, NO];
            }
            // The patch for the in-flight request has landed
            var target = st.want || null;
            if (target && rendered && rendered.cull && needsRequest(target, st.sent || null)) {
                // Don't request from here: this callback runs in the chain started by the
                // server's answer, and a request fired inside that chain re-triggers the same
                // server callback and was being dropped. Mark it due; the watchdog tick
                // (outside the chain) sends it.
                logDecision('held move due (#' + ackId + ' landed' + applyNote() + ')', target, st.sent || null);
                return [{view: st.view, sent: st.sent || null, pending: false, pendingAt: 0, want: null,
                         retries: 0, due: target},
                        NO, busyStyle(true), false];
            }
            logDecision('patch landed #' + ackId + applyNote(), st.view, st.sent || null);
            return [{view: st.view, sent: st.sent || null, pending: false, pendingAt: 0, want: null, retries: 0},
                    NO, busyStyle(false), true];
        }
        """
        )

        # Watchdog: while a request is pending, check once a second whether its answer is
        # overdue. If so, ask again for where the user is now (held move, else current view);
        # after MAX_RETRIES give up so the map never stays stuck waiting.
        viewport_watchdog_js = (
            "function(n, store, count, rendered, traceIndex) {\n"
            "    var NO = window.dash_clientside.no_update;\n"
            + viewport_helpers
            + """
            var st = store || {};
            if (!st.pending && st.due) {
                // A held move marked due when the last answer landed
                if (!(rendered && rendered.cull) || !needsRequest(st.due, st.sent || null)) {
                    return [Object.assign({}, st, {due: null}), NO, busyStyle(false), true];
                }
                logDecision('REQUEST #' + ((count || 0) + 1) + ' (held move)', st.due, st.sent || null);
                return [{view: st.view, sent: st.due, pending: true, pendingAt: Date.now(), want: null,
                         retries: 0, due: null},
                        (count || 0) + 1, busyStyle(true), false];
            }
            if (!st.pending) { return [NO, NO, busyStyle(false), true]; }
            if (Date.now() - (st.pendingAt || 0) < PENDING_TIMEOUT_MS) { return [NO, NO, NO, NO]; }
            var retries = st.retries || 0;
            var target = st.want || st.view || null;
            if (retries >= MAX_RETRIES || !(rendered && rendered.cull)) {
                logDecision('GAVE UP after ' + retries + ' retries', target, st.sent || null);
                return [{view: st.view, sent: st.sent || null, pending: false, pendingAt: 0, want: null, retries: 0},
                        NO, busyStyle(false), true];
            }
            logDecision('RETRY #' + ((count || 0) + 1) + ' (no answer to #' + count + ')', target, st.sent || null);
            return [{view: st.view, sent: target, pending: true, pendingAt: Date.now(), want: null,
                     retries: retries + 1},
                    (count || 0) + 1, busyStyle(true), false];
        }
        """
        )

        # Wheel zoom emits a relayout at every ~50 ms pause between wheel ticks. A figure
        # update (viewport patch, catalog windowing) landing between ticks makes Plotly drop
        # the ticks not yet committed and then reapply them: the zoom jumps back and forth.
        # So the axis changes are passed on (to map-settled-relayout) only once the map has
        # been still for MAP_SETTLE_MS, as the globe tracker does.
        # The same callback installs the map's wheel zoom (in place of Plotly's scrollZoom),
        # which also keeps the wheel from scrolling the page over the plot area (outside
        # it, on margins, axis labels and legend, the page scrolls).
        self.app.clientside_callback(
            """
            function(relayout) {
                var dc = window.dash_clientside;
                var MAP_SETTLE_MS = 300;
                var host = document.getElementById('cluster-plot');
                if (host && !host._cvWheelZoom) {
                    host._cvWheelZoom = true;
                    // Our own wheel zoom (Plotly's scrollZoom is off for this graph: it ran
                    // several wheel handlers at once, each re-sending its own stale copy of the
                    // ranges, so RA and Dec drifted apart and flickered after the wheel stopped).
                    // Both axes always scale by the same factor around the cursor, so the
                    // aspect ratio (fixed or free) is kept. Zoom steps are accumulated and
                    // applied as one relayout at a time, never more than one in flight.
                    var WZ = {factor: 1, fx: 0.5, fy: 0.5, busy: false, frame: 0, base: null, lastApply: 0};
                    var wzPlot = function() { return host.querySelector('.js-plotly-plot'); };
                    var wzApply = function() {
                        WZ.frame = 0;
                        if (WZ.busy || WZ.factor === 1) { return; }
                        var gd = wzPlot(), fl = gd && gd._fullLayout;
                        if (!fl || !fl.xaxis || !fl.yaxis || !fl.xaxis.range || !fl.yaxis.range) { WZ.factor = 1; return; }
                        // Chain on the ranges we last set while zooming, so steps applied in quick
                        // succession compound even before Plotly has redrawn; after a pause
                        // (box zoom, reset, pan) start again from what is on screen
                        var fresh = !WZ.base || (Date.now() - WZ.lastApply) > 500;
                        var xr = fresh ? fl.xaxis.range.map(Number) : WZ.base.x;
                        var yr = fresh ? fl.yaxis.range.map(Number) : WZ.base.y;
                        var f = WZ.factor;
                        WZ.factor = 1;
                        var cx = xr[0] + (xr[1] - xr[0]) * WZ.fx, cy = yr[0] + (yr[1] - yr[0]) * WZ.fy;
                        var nx = [cx + (xr[0] - cx) * f, cx + (xr[1] - cx) * f];
                        var ny = [cy + (yr[0] - cy) * f, cy + (yr[1] - cy) * f];
                        WZ.base = {x: nx, y: ny};
                        WZ.lastApply = Date.now();
                        WZ.busy = true;
                        var upd = {'xaxis.range[0]': nx[0], 'xaxis.range[1]': nx[1],
                                   'yaxis.range[0]': ny[0], 'yaxis.range[1]': ny[1]};
                        // _guiRelayout records the change as a user edit, so uirevision keeps
                        // it when a figure update (viewport patch) lands afterwards
                        var P = window.Plotly, done = function() {
                            WZ.busy = false;
                            if (WZ.factor !== 1 && !WZ.frame) { WZ.frame = requestAnimationFrame(wzApply); }
                        };
                        var p;
                        try { p = (P._guiRelayout || P.relayout)(gd, upd); } catch (err) { p = null; }
                        if (p && p.then) { p.then(done, done); } else { done(); }
                    };
                    host.addEventListener('wheel', function(e) {
                        var gd = wzPlot(), drag = gd && gd.querySelector('.nsewdrag');
                        // Nothing rendered yet: leave the wheel to the page. Zooming the empty
                        // placeholder would be kept by the first Render (it keeps the current
                        // zoom), drawing the catalog at an empty patch of sky near RA 0
                        if (!drag || !gd.data || !gd.data.length) { return; }
                        // Only over the plot area itself: on the margins, axis labels, title
                        // and legend the wheel scrolls the page as usual
                        var r = drag.getBoundingClientRect();
                        if (e.clientX < r.left || e.clientX > r.right ||
                            e.clientY < r.top || e.clientY > r.bottom) { return; }
                        e.preventDefault();  // never scroll the page (or browser-zoom on pinch) over the plot area
                        var dy = e.deltaY, dx = e.deltaX;
                        if (!e.ctrlKey && Math.abs(dx) > Math.abs(dy)) { return; }  // sideways swipe: ignore
                        if (e.deltaMode === 1) { dy *= 40; } else if (e.deltaMode === 2) { dy *= 800; }
                        if (e.ctrlKey) { dy *= 4; }  // touchpad pinch: small deltas, flagged with ctrlKey
                        dy = Math.max(-20, Math.min(20, dy));  // a mouse notch -> ~10 % zoom, like Plotly
                        if (!dy) { return; }
                        WZ.fx = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
                        WZ.fy = Math.max(0, Math.min(1, (r.bottom - e.clientY) / r.height));
                        WZ.factor *= Math.exp(dy / 200);
                        if (!WZ.frame) { WZ.frame = requestAnimationFrame(wzApply); }
                    }, {passive: false});
                }
                if (!relayout) { return dc.no_update; }
                var axes = Object.keys(relayout).some(function(k) {
                    // The ratio set below is not a view change
                    return (k.indexOf('xaxis') === 0 || k.indexOf('yaxis') === 0)
                        && k.indexOf('scaleratio') === -1;
                });
                if (!axes) { return dc.no_update; }  // legend, dragmode, ...: nobody downstream needs them
                clearTimeout(window._cvMapSettleTimer);
                window._cvMapSettleTimer = setTimeout(function() {
                    // Fixed aspect: once the map is still, set the RA scale for the Dec of the
                    // view (Plotly then adjusts a range; the plot area keeps its size)
                    var gd = host && host.querySelector('.js-plotly-plot'), fl = gd && gd._fullLayout;
                    if (fl && fl.xaxis && fl.yaxis && fl.xaxis.scaleanchor === 'y' && fl.yaxis.range
                        && window.cvScaleRatio && window.Plotly) {
                        var s = window.cvScaleRatio((Number(fl.yaxis.range[0]) + Number(fl.yaxis.range[1])) / 2);
                        if (Math.abs(s - Number(fl.xaxis.scaleratio)) > 0.005 * s) {
                            window.Plotly.relayout(gd, {'xaxis.scaleratio': s});
                        }
                    }
                    dc.set_props('map-settled-relayout', {data: relayout});
                }, MAP_SETTLE_MS);
                return dc.no_update;
            }
            """,
            Output("map-settled-relayout", "data"),
            Input("cluster-plot", "relayoutData"),
        )

        self.app.clientside_callback(
            viewport_relayout_js,
            [
                Output("view-bounds-store", "data"),
                Output("viewport-request", "data"),
                Output("viewport-busy", "style"),
                Output("viewport-watchdog", "disabled"),
            ],
            Input("map-settled-relayout", "data"),
            [
                State("view-bounds-store", "data"),
                State("viewport-request", "data"),
                State("rendered-meta-store", "data"),
                State("cluster-trace-index-store", "data"),
                State("view-mode-store", "data"),
            ],
            prevent_initial_call=True,
        )

        self.app.clientside_callback(
            viewport_index_js,
            [
                Output("view-bounds-store", "data", allow_duplicate=True),
                Output("viewport-request", "data", allow_duplicate=True),
                Output("viewport-busy", "style", allow_duplicate=True),
                Output("viewport-watchdog", "disabled", allow_duplicate=True),
            ],
            Input("viewport-ack", "data"),
            [
                State("view-bounds-store", "data"),
                State("viewport-request", "data"),
                State("rendered-meta-store", "data"),
                State("cluster-plot", "figure"),
            ],
            prevent_initial_call=True,
        )

        self.app.clientside_callback(
            viewport_watchdog_js,
            [
                Output("view-bounds-store", "data", allow_duplicate=True),
                Output("viewport-request", "data", allow_duplicate=True),
                Output("viewport-busy", "style", allow_duplicate=True),
                Output("viewport-watchdog", "disabled", allow_duplicate=True),
            ],
            Input("viewport-watchdog", "n_intervals"),
            [
                State("view-bounds-store", "data"),
                State("viewport-request", "data"),
                State("rendered-meta-store", "data"),
                State("cluster-trace-index-store", "data"),
            ],
            prevent_initial_call=True,
        )

        # A new catalog file invalidates the figure on screen: next Render is a full one
        self.app.clientside_callback(
            """
            function(n) { return n ? null : window.dash_clientside.no_update; }
            """,
            Output("rendered-meta-store", "data", allow_duplicate=True),
            Input("apply-file-config-button", "n_clicks"),
            prevent_initial_call=True,
        )

        # Where the filter-dependent cluster traces sit in the figure (for incremental Apply).
        # Name rules mirror TraceRegistry: CLUSTER, MATCHED_PAIR and SELECTED_CLUSTER types.
        self.app.clientside_callback(
            """
            function(figure) {
                const data = (figure && figure.data) || [];
                const cluster = [];
                let hasCatred = false;
                // Culling info the server put on the cluster traces (TraceCreator.create_cluster_traces)
                let density = false, cullMargin = null, viewCount = null, densityThreshold = null;
                data.forEach((trace, i) => {
                    const name = trace.name || '';
                    if (name.startsWith('CATRED')) { hasCatred = true; }
                    const meta = trace.meta;
                    if (meta && typeof meta === 'object' && 'cull_margin' in meta) {
                        if (meta.density) {
                            density = true;
                            viewCount = meta.view_count != null ? meta.view_count : null;
                            densityThreshold = meta.density_threshold != null ? meta.density_threshold : null;
                        }
                        if (meta.cull_margin != null) { cullMargin = meta.cull_margin; }
                    }
                    // A galaxy catalog is never a cluster trace, whatever its name
                    if (meta && typeof meta === 'object' && (meta.kind === 'catalog' || meta.kind === 'catalog_match')) { return; }
                    if (name.includes('Merged') || name.includes('Unmerged')
                        || name.includes('(Enhanced)') || name.includes('Cluster in Proximity')
                        || name === 'Matched Pair' || name === '__selected_cluster__') {
                        cluster.push(i);
                    }
                });
                return {cluster: cluster, has_catred: hasCatred, n: data.length,
                        density: density, cull_margin: cullMargin,
                        view_count: viewCount, density_threshold: densityThreshold};
            }
            """,
            Output("cluster-trace-index-store", "data"),
            Input("cluster-plot", "figure"),
        )

        # Only the selected algorithm's SNR filter is shown
        self.app.clientside_callback(
            """
            function(algorithm) {
                const show = {display: 'block'}, hide = {display: 'none'};
                return [algorithm === 'AMICO' ? hide : show, algorithm === 'PZWAV' ? hide : show];
            }
            """,
            [Output("snr-pzwav-container", "style"), Output("snr-amico-container", "style")],
            Input("algorithm-dropdown", "value"),
        )

        # Clear the uploaded cluster-ID list
        self.app.clientside_callback(
            """
            function(n) { return [null, null]; }
            """,
            [Output("idcluster-upload", "contents"), Output("idcluster-upload", "filename")],
            Input("idcluster-clear-button", "n_clicks"),
            prevent_initial_call=True,
        )

        for slider_id, readout_id in self.RANGE_SLIDER_READOUTS.items():
            # Two-way sync: slider <-> min/max number inputs
            self.app.clientside_callback(
                """
                function(value, lo, hi, min, max) {
                    const nu = window.dash_clientside.no_update;
                    const ctx = window.dash_clientside.callback_context;
                    const fromInput = ctx.triggered.some(
                        t => t.prop_id.endsWith('-lo.value') || t.prop_id.endsWith('-hi.value')
                    );
                    const round = x => Math.round(x * 100) / 100;
                    if (!fromInput) {
                        if (!value) { return [nu, nu, nu]; }
                        return [nu, round(value[0]), round(value[1])];
                    }
                    const num = (x, fallback) =>
                        (x === null || x === undefined || x === '' || isNaN(x)) ? fallback : Number(x);
                    let a = num(lo, value ? value[0] : min);
                    let b = num(hi, value ? value[1] : max);
                    a = Math.min(Math.max(a, min), max);
                    b = Math.min(Math.max(b, min), max);
                    if (a > b) { [a, b] = [b, a]; }
                    return [[a, b], a, b];
                }
                """,
                [
                    Output(slider_id, "value", allow_duplicate=True),
                    Output(f"{slider_id}-lo", "value"),
                    Output(f"{slider_id}-hi", "value"),
                ],
                [
                    Input(slider_id, "value"),
                    Input(f"{slider_id}-lo", "value"),
                    Input(f"{slider_id}-hi", "value"),
                ],
                [State(slider_id, "min"), State(slider_id, "max")],
                prevent_initial_call=True,
            )

            # Readout: selected cut, data range, and whether the plot reflects it
            self.app.clientside_callback(
                """
                function(value, min, max, disabled, applied) {
                    const span = (text, className) => ({
                        namespace: 'dash_html_components', type: 'Span',
                        props: {children: text, className: className}
                    });
                    if (disabled) {
                        return [[span('No data for this column', 'range-readout-range')],
                                'range-readout is-empty'];
                    }
                    if (!value) { return ['', 'range-readout']; }
                    const f = x => Number(x).toFixed(2);
                    const children = [
                        span(f(value[0]) + ' – ' + f(value[1]), 'range-readout-value'),
                        span('of ' + f(min) + ' – ' + f(max), 'range-readout-range'),
                    ];
                    const last = applied ? applied['%s'] : null;
                    const pending = last && (
                        Math.abs(last[0] - value[0]) > 1e-9 || Math.abs(last[1] - value[1]) > 1e-9
                    );
                    if (pending) {
                        children.push(span('Not applied', 'range-readout-flag'));
                        return [children, 'range-readout is-pending'];
                    }
                    return [children, 'range-readout'];
                }
                """
                % slider_id,
                [Output(readout_id, "children"), Output(readout_id, "className")],
                [
                    Input(slider_id, "value"),
                    Input(slider_id, "min"),
                    Input(slider_id, "max"),
                    Input(slider_id, "disabled"),
                    Input("applied-filters-store", "data"),
                ],
            )

    def _setup_button_text_callbacks(self):
        """Setup callbacks to update button text based on current settings"""

        @self.app.callback(
            Output("render-button", "children"),
            [Input("render-button", "n_clicks"), Input("algorithm-dropdown", "value")],
            prevent_initial_call=False,
        )
        def update_main_button_text(n_clicks, algorithm):
            """Name the action: first render, then re-render for the selected algorithm"""
            if not n_clicks:
                return [html.I(className="fas fa-play me-2"), "Render clusters"]
            label = f"Re-render · {algorithm}" if algorithm else "Re-render"
            return [html.I(className="fas fa-redo me-2"), label]

    def _setup_button_state_callbacks(self):
        """Setup callbacks to enable/disable buttons based on conditions"""

        @self.app.callback(
            Output("tab-cluster-members-button", "disabled"),
            Input("render-button", "n_clicks"),
            prevent_initial_call=False,
        )
        def toggle_cluster_members_button(n_clicks):
            """Disable Cluster Members buttons if members catalog not configured or not yet rendered."""
            n_clicks = n_clicks or 0
            if n_clicks == 0:
                return True
            if self.config is None:
                return True
            members_xml = self.config.get_gluematchcat_members_xml()
            disabled = members_xml is None
            return disabled

        @self.app.callback(
            [
                Output("idcluster-clear-button", "style"),
                Output("idcluster-status-display", "children"),
            ],
            [
                Input("idcluster-upload", "contents"),
                Input("idcluster-upload", "filename"),
            ],
            prevent_initial_call=False,
        )
        def enable_idcluster_button(upload_contents, upload_filename):
            """Show the uploaded entry count and offer to clear the list."""
            hidden, shown = {"display": "none"}, {"display": "inline-block"}
            if not upload_contents or not upload_filename:
                return hidden, "No ID list uploaded"

            try:
                idcluster_array = get_idclusters_array(upload_contents, upload_filename)
                count = int(idcluster_array.size) if idcluster_array is not None else 0
                return shown, f"{count} cluster IDs from {upload_filename}"

            except Exception as error:
                return shown, f"Could not read {upload_filename}: {error}. Check it has one ID per line."

        @self.app.callback(
            [
                Output("matching-clusters-switch", "disabled"),
                Output("matching-clusters-help", "children"),
            ],
            [Input("algorithm-dropdown", "value")],
            prevent_initial_call=False,
        )
        def toggle_matching_clusters_switch(algorithm):
            """Enable matching-clusters-switch only when algorithm is BOTH; the hint below it
            says it needs both catalogs (or, when enabled, what the ovals show)"""
            is_disabled = algorithm != "BOTH"
            logger.debug(f"Algorithm {algorithm}: matching switch disabled={is_disabled}")
            return is_disabled, (MATCHING_NEEDS_BOTH_HINT if is_disabled else MATCHING_READY_HINT)

        @self.app.callback(
            [
                Output("cltile-info-switch", "disabled"),
                Output("cltile-info-switch", "value"),
                Output("cltile-info-switch-help-text", "children"),
                Output("unmerged-clusters-switch", "disabled"),
                Output("unmerged-clusters-switch", "value"),
                Output("unmerged-clusters-switch-help-text", "children"),
            ],
            [Input("algorithm-dropdown", "value"), Input("render-button", "n_clicks")],
            prevent_initial_call=False,
        )
        def toggle_individual_cltile_switches(algorithm, _render_clicks):
            """Disable CL-tile-dependent switches when individual tile data is unavailable."""
            return self._get_individual_cltile_switch_state(algorithm)

        @self.app.callback(
            [
                Output("browse-file-button", "disabled"),
                Output("browse-file-button", "title"),
            ],
            [Input("browse-file-button", "n_clicks")],
            prevent_initial_call=False,
        )
        def disable_browse_button_if_no_config(n_clicks):
            """Disable browse button if gluematchcat_clusters is not configured"""
            if self.config is None:
                return True, "Configuration not available"
            
            # Check if gluematchcat_clusters is configured
            gluematchcat_clusters_xml = self.config.get_gluematchcat_clusters_xml()
            if gluematchcat_clusters_xml is None:
                return True, "GlueMatchCat XML file not configured in config.ini"
            
            return False, "Browse for file"

    def _get_individual_cltile_switch_state(self, algorithm):
        """Compute disabled/value/help text state for CL-tile-dependent switches."""
        is_available = True
        unavailable_message = self.NO_INDIVIDUAL_CLTILE_DATA_MESSAGE

        if self.data_loader and hasattr(self.data_loader, "get_individual_cltile_data_availability"):
            is_available, unavailable_message = self.data_loader.get_individual_cltile_data_availability(
                algorithm
            )

        if is_available:
            return (
                False,
                dash.no_update,
                self.DEFAULT_CLTILE_INFO_HELP_TEXT,
                False,
                dash.no_update,
                self.DEFAULT_UNMERGED_HELP_TEXT,
            )

        return True, False, unavailable_message, True, False, unavailable_message

    def _setup_catred_visibility_callback(self):
        """Setup clientside callback to show/hide CATRED controls based on catred-mode-switch"""
        self.app.clientside_callback(
            """
            function(catredEnabled) {
                // Convert boolean to display style
                let displayStyle = catredEnabled ? 'block' : 'none';
                
                // Return the display style for all 3 container elements
                return [
                    {display: displayStyle},
                    {display: displayStyle}, 
                    {display: displayStyle}
                ];
            }
            """,
            [
                Output("catred-threshold-container", "style"),
                Output("magnitude-limit-container", "style"),
            ],
            #  Output('catred-controls-container', 'style')],
            [Input("catred-mode-switch", "value")],
            prevent_initial_call=False,
        )

    def _setup_catred_render_color_callback(self):
        """Clientside callback: update CATRED MER Tile trace marker color without re-render.

        Uses JS spread to shallow-clone only the affected trace objects, leaving large
        data arrays (x, y, customdata) as shared references — no extra allocation.
        Triggered by the color picker; figure is read as State so figure changes alone
        do not re-trigger this callback.
        """
        self.app.clientside_callback(
            """
            function(markerColor, figure) {
                if (!figure || !figure.data || !markerColor) {
                    return window.dash_clientside.no_update;
                }
                var changed = false;
                var newData = figure.data.map(function(trace) {
                    var kind = trace.meta && trace.meta.kind;  // galaxy catalogs are left alone
                    if (trace.name && kind !== 'catalog' && kind !== 'catalog_match' &&
                            trace.name.indexOf('CATRED') !== -1 &&
                            trace.name.indexOf('MER Tile') !== -1) {
                        changed = true;
                        return Object.assign({}, trace, {
                            marker: Object.assign({}, trace.marker, {
                                line: Object.assign({}, trace.marker && trace.marker.line,
                                                    {color: markerColor})
                            })
                        });
                    }
                    return trace;
                });
                if (!changed) return window.dash_clientside.no_update;
                return Object.assign({}, figure, {data: newData});
            }
            """,
            Output("cluster-plot", "figure", allow_duplicate=True),
            Input("catred-render-marker-color", "value"),
            State("cluster-plot", "figure"),
            prevent_initial_call=True,
        )

    def _setup_catred_box_color_callback(self):
        """Clientside callback: update CATRED Boxed trace marker color without re-render.

        Mirrors _setup_catred_render_color_callback but targets traces named
        'CATRED * - Boxed' (cluster-click box panel) instead of 'CATRED * MER Tile'.
        """
        self.app.clientside_callback(
            """
            function(markerColor, figure) {
                if (!figure || !figure.data || !markerColor) {
                    return window.dash_clientside.no_update;
                }
                var changed = false;
                var newData = figure.data.map(function(trace) {
                    var kind = trace.meta && trace.meta.kind;  // galaxy catalogs are left alone
                    if (trace.name && kind !== 'catalog' && kind !== 'catalog_match' &&
                            trace.name.indexOf('CATRED') !== -1 &&
                            trace.name.indexOf('Boxed') !== -1) {
                        changed = true;
                        return Object.assign({}, trace, {
                            marker: Object.assign({}, trace.marker, {
                                line: Object.assign({}, trace.marker && trace.marker.line,
                                                    {color: markerColor})
                            })
                        });
                    }
                    return trace;
                });
                if (!changed) return window.dash_clientside.no_update;
                return Object.assign({}, figure, {data: newData});
            }
            """,
            Output("cluster-plot", "figure", allow_duplicate=True),
            Input("tab-catred-marker-color-picker", "value"),
            State("cluster-plot", "figure"),
            prevent_initial_call=True,
        )

    def _setup_members_color_callback(self):
        """Clientside callback: update cluster members marker color and size without re-render.

        Mirrors _setup_catred_box_color_callback for traces named 'Members (ID ...)'.
        Members markers are open symbols coloured by both marker.color and line.color.
        """
        self.app.clientside_callback(
            """
            function(markerColor, markerSize, figure) {
                if (!figure || !figure.data) {
                    return window.dash_clientside.no_update;
                }
                var size = Number(markerSize);
                var hasSize = markerSize !== null && markerSize !== undefined &&
                              markerSize !== '' && isFinite(size) && size > 0;
                if (!markerColor && !hasSize) {
                    return window.dash_clientside.no_update;
                }
                var changed = false;
                var newData = figure.data.map(function(trace) {
                    if (trace.name && trace.name.indexOf('Members (ID') === 0) {
                        changed = true;
                        var marker = Object.assign({}, trace.marker);
                        if (markerColor) {
                            marker.color = markerColor;
                            marker.line = Object.assign({}, marker.line, {color: markerColor});
                        }
                        if (hasSize) {
                            marker.size = size;
                        }
                        return Object.assign({}, trace, {marker: marker});
                    }
                    return trace;
                });
                if (!changed) return window.dash_clientside.no_update;
                return Object.assign({}, figure, {data: newData});
            }
            """,
            Output("cluster-plot", "figure", allow_duplicate=True),
            Input("tab-members-marker-color-picker", "value"),
            Input("tab-members-marker-size", "value"),
            State("cluster-plot", "figure"),
            prevent_initial_call=True,
        )

    def _setup_collapsible_callbacks(self):
        """Open/close sidebar sections; the toggle's class drives the chevron"""
        for section in self.SIDEBAR_SECTIONS:
            self.app.clientside_callback(
                """
                function(n, isOpen) { return !isOpen; }
                """,
                Output(f"{section}-collapse", "is_open"),
                Input(f"{section}-toggle", "n_clicks"),
                State(f"{section}-collapse", "is_open"),
                prevent_initial_call=True,
            )
            self.app.clientside_callback(
                """
                function(isOpen) {
                    return isOpen
                        ? ['section-toggle is-open', 'sidebar-section is-open', 'section-header is-open']
                        : ['section-toggle', 'sidebar-section', 'section-header'];
                }
                """,
                [
                    Output(f"{section}-toggle", "className"),
                    Output(f"{section}-section", "className"),
                    Output(f"{section}-header", "className"),
                ],
                Input(f"{section}-collapse", "is_open"),
            )

    @staticmethod
    def apply_log_level(value):
        """Sidebar log level: on page load (value None) show the running level;
        otherwise switch to the chosen one. Returns (select value, status text)."""
        current = current_level()
        if not value:
            return current, f"Now {current}."
        value = str(value).upper()
        if value not in LEVELS or value == current:
            return current, f"Now {current}."
        message = f"Log level set to {value} from the sidebar (was {current})"
        # Log at whichever of the two levels shows INFO (the old one when going quieter)
        if LEVELS.index(value) < LEVELS.index(current):
            setup_logging(value)
            logger.info(message)
        else:
            logger.info(message)
            setup_logging(value)
        return value, f"Now {value}."

    def _setup_log_level_callback(self):
        """Sidebar Configuration > Terminal log level (applied at once, not saved)."""

        @self.app.callback(
            Output("log-level-select", "value"),
            Output("log-level-status", "children"),
            Input("log-level-select", "value"),
            prevent_initial_call=False,
        )
        def set_log_level(value):
            return self.apply_log_level(value)

    def _setup_config_display_callback(self):
        """Setup callback to display configuration parameters"""

        @self.app.callback(
            [
                Output("config-merged-catalog", "children"),
                Output("config-detintile-list", "children"),
            ],
            [Input("render-button", "n_clicks"), Input("algorithm-dropdown", "value")],
            prevent_initial_call=False,
        )
        def display_config_info(n_clicks, algorithm):
            """Display current configuration parameters"""
            if self.config is None:
                return (
                    html.Div(
                        [
                            dbc.Badge("Not Available", color="warning", className="me-2"),
                            html.Span("Configuration not loaded", className="text-muted"),
                        ]
                    ),
                    html.Div(
                        [
                            dbc.Badge("Not Available", color="warning", className="me-2"),
                            html.Span("Configuration not loaded", className="text-muted"),
                        ]
                    ),
                )

            try:
                # Get merged catalog file
                gluematchcat_path = self.config.get_gluematchcat_clusters_xml()
                
                merged_catalog_display = None
                if gluematchcat_path and os.path.exists(gluematchcat_path):
                    # Show abbreviated path (last 2 segments + filename)
                    path_parts = Path(gluematchcat_path).parts
                    if len(path_parts) > 2:
                        short_path = str(Path(*path_parts[-2:]))
                    else:
                        short_path = os.path.basename(gluematchcat_path)
                    
                    merged_catalog_display = html.Div(
                        [
                            dbc.Badge("GlueMatchCat", color="success", className="me-2"),
                            html.Span(
                                short_path,
                                className="text-primary font-monospace small",
                                title=gluematchcat_path,
                                style={"cursor": "help"},
                            ),
                        ]
                    )
                else:
                    # Try algorithm-specific merged catalog
                    try:
                        mergedet_files = self.config.get_mergedetcat_xml_files(algorithm)
                        if mergedet_files:
                            # Get the first available file
                            first_key = next(iter(mergedet_files))
                            mergedet_path = mergedet_files[first_key]
                            
                            if mergedet_path and os.path.exists(mergedet_path):
                                path_parts = Path(mergedet_path).parts
                                if len(path_parts) > 2:
                                    short_path = str(Path(*path_parts[-2:]))
                                else:
                                    short_path = os.path.basename(mergedet_path)
                                
                                merged_catalog_display = html.Div(
                                    [
                                        dbc.Badge(f"MergeDetCat ({algorithm})", color="info", className="me-2"),
                                        html.Span(
                                            short_path,
                                            className="text-primary font-monospace small",
                                            title=mergedet_path,
                                            style={"cursor": "help"},
                                        ),
                                    ]
                                )
                            else:
                                merged_catalog_display = html.Div(
                                    [
                                        dbc.Badge("Not Found", color="danger", className="me-2"),
                                        html.Span("File configured but missing", className="text-muted small"),
                                    ]
                                )
                        else:
                            merged_catalog_display = html.Div(
                                [
                                    dbc.Badge("Not Configured", color="warning", className="me-2"),
                                    html.Span("No merged catalog configured", className="text-muted small"),
                                ]
                            )
                    except Exception as e:
                        merged_catalog_display = html.Div(
                            [
                                dbc.Badge("Error", color="danger", className="me-2"),
                                html.Span(f"Error: {str(e)}", className="text-danger small"),
                            ]
                        )

                # Get DetInTile list files
                detintile_display = None
                try:
                    detintile_files = self.config.get_detintile_list_files(algorithm)
                    if detintile_files:
                        detintile_items = []
                        for key, json_path in detintile_files.items():
                            if json_path and os.path.exists(json_path):
                                path_parts = Path(json_path).parts
                                if len(path_parts) > 2:
                                    short_path = str(Path(*path_parts[-2:]))
                                else:
                                    short_path = os.path.basename(json_path)
                                
                                # Extract algorithm name from key
                                algo_name = key.replace("detintile_", "").replace("_list", "").upper()
                                
                                detintile_items.append(
                                    html.Div(
                                        [
                                            dbc.Badge(algo_name, color="primary", className="me-2"),
                                            html.Span(
                                                short_path,
                                                className="text-info font-monospace small",
                                                title=json_path,
                                                style={"cursor": "help"},
                                            ),
                                        ],
                                        className="mb-1",
                                    )
                                )
                            else:
                                algo_name = key.replace("detintile_", "").replace("_list", "").upper()
                                detintile_items.append(
                                    html.Div(
                                        [
                                            dbc.Badge(algo_name, color="danger", className="me-2"),
                                            html.Span("File missing", className="text-muted small"),
                                        ],
                                        className="mb-1",
                                    )
                                )
                        
                        detintile_display = html.Div(detintile_items)
                    else:
                        detintile_display = html.Div(
                            [
                                dbc.Badge("Not Configured", color="warning", className="me-2"),
                                html.Span("No tile list configured", className="text-muted small"),
                            ]
                        )
                except Exception as e:
                    detintile_display = html.Div(
                        [
                            dbc.Badge("Error", color="danger", className="me-2"),
                            html.Span(f"Error: {str(e)}", className="text-danger small"),
                        ]
                    )

                return merged_catalog_display, detintile_display

            except Exception as e:
                error_display = html.Div(
                    [
                        dbc.Badge("Error", color="danger", className="me-2"),
                        html.Span(str(e), className="text-danger small"),
                    ]
                )
                return error_display, error_display

    def _setup_file_configuration_callback(self):
        """Setup callback to display current gluematchcat file"""

        @self.app.callback(
            Output("gluematchcat-file-display", "value"),
            [Input("render-button", "n_clicks")],
            prevent_initial_call=False,
        )
        def display_current_file(n_clicks):
            """Display current gluematchcat XML file basename"""
            if self.config is None:
                return "Config not available"

            try:
                gluematchcat_path = self.config.get_gluematchcat_clusters_xml()
                if gluematchcat_path and os.path.exists(gluematchcat_path):
                    return os.path.basename(gluematchcat_path)
                else:
                    return "No file configured"
            except Exception as e:
                return f"Error: {str(e)}"

    def _setup_file_browser_callbacks(self):
        """Setup callbacks for file browser modal"""

        # Open file browser modal when browse button is clicked
        @self.app.callback(
            [
                Output("file-browser-modal", "is_open"),
                Output("file-browser-directory", "value"),
            ],
            [
                Input("browse-file-button", "n_clicks"),
                Input("file-browser-close", "n_clicks"),
                Input("file-browser-cancel", "n_clicks"),
                Input("file-browser-select", "n_clicks"),
            ],
            [State("file-browser-modal", "is_open")],
            prevent_initial_call=True,
        )
        def toggle_file_browser(browse_clicks, close_clicks, cancel_clicks, select_clicks, is_open):
            """Toggle file browser modal and initialize directory"""
            ctx = callback_context
            if not ctx.triggered:
                return dash.no_update, dash.no_update

            button_id = ctx.triggered[0]["prop_id"].split(".")[0]

            if button_id == "browse-file-button":
                # Check if gluematchcat_clusters is configured
                if self.config is None or self.config.get_gluematchcat_clusters_xml() is None:
                    # Don't open modal if not configured
                    return False, dash.no_update
                
                # Get default directory from config
                default_dir = ""
                if self.config and hasattr(self.config, "gluematchcat_dir"):
                    default_dir = self.config.gluematchcat_dir or ""
                return True, default_dir
            else:
                # Close modal
                return False, dash.no_update

        # List files when directory changes or refresh is clicked
        @self.app.callback(
            Output("file-browser-list", "children"),
            [
                Input("file-browser-directory", "value"),
                Input("file-browser-refresh", "n_clicks"),
            ],
            prevent_initial_call=False,
        )
        def list_files(directory, refresh_clicks):
            """List XML files in the specified directory"""
            if not directory or not os.path.exists(directory):
                return html.Div(
                    [
                        html.I(className="fas fa-exclamation-triangle text-warning me-2"),
                        "Invalid or empty directory path",
                    ],
                    className="text-muted text-center p-3",
                )

            try:
                # Find all XML files in directory
                xml_files = []
                leveldeep = 0
                while leveldeep <= 2:  # Search up to 2 levels deep
                    pattern = os.path.join(directory, *["*"] * leveldeep, "unified_clusters*.xml")
                    xml_files.extend(glob.glob(pattern))
                    leveldeep += 1

                if not xml_files:
                    return html.Div(
                        [
                            html.I(className="fas fa-folder-open text-muted me-2"),
                            "No XML files found in this directory",
                        ],
                        className="text-muted text-center p-3",
                    )

                # Create clickable list of files
                file_list = []
                for xml_file in sorted(xml_files):
                    filename = os.path.relpath(xml_file, directory)
                    file_list.append(
                        dbc.Button(
                            [
                                html.I(className="fas fa-file-code me-2"),
                                filename,
                            ],
                            id={"type": "file-item", "index": xml_file},
                            color="light",
                            className="w-100 text-start mb-2",
                            size="sm",
                            n_clicks=0,
                        )
                    )

                return html.Div(file_list)

            except Exception as e:
                return html.Div(
                    [
                        html.I(className="fas fa-exclamation-circle text-danger me-2"),
                        f"Error reading directory: {str(e)}",
                    ],
                    className="text-danger p-3",
                )

        # Store selected file and enable select button
        @self.app.callback(
            [
                Output("selected-file-path", "data"),
                Output("file-browser-select", "disabled"),
            ],
            [Input({"type": "file-item", "index": ALL}, "n_clicks")],
            [State({"type": "file-item", "index": ALL}, "id")],
            prevent_initial_call=True,
        )
        def select_file(n_clicks_list, button_ids):
            """Store selected file path when a file is clicked"""
            ctx = callback_context
            if not ctx.triggered or not any(n_clicks_list):
                return dash.no_update, dash.no_update

            # Find which button was clicked
            triggered_id = ctx.triggered_id
            if triggered_id and isinstance(triggered_id, dict):
                selected_path = triggered_id.get("index")
                if selected_path:
                    return selected_path, False

            return dash.no_update, dash.no_update

        # Apply selected file to input when Select button is clicked
        @self.app.callback(
            Output("gluematchcat-file-input", "value"),
            [Input("file-browser-select", "n_clicks")],
            [State("selected-file-path", "data")],
            prevent_initial_call=True,
        )
        def apply_selected_file(select_clicks, selected_path):
            """Apply selected file path to the input field"""
            if selected_path:
                return selected_path
            return dash.no_update

        # Enable apply button when file input changes
        @self.app.callback(
            Output("apply-file-config-button", "disabled"),
            [Input("gluematchcat-file-input", "value")],
            prevent_initial_call=False,
        )
        def enable_apply_button(file_path):
            """Enable apply button when a valid file path is entered"""
            if file_path and file_path.strip() and file_path.endswith(".xml"):
                return False
            return True

        # Handle apply button click
        @self.app.callback(
            [
                Output("file-config-status", "children"),
                Output("gluematchcat-file-display", "value", allow_duplicate=True),
            ],
            [Input("apply-file-config-button", "n_clicks")],
            [State("gluematchcat-file-input", "value")],
            prevent_initial_call=True,
        )
        def apply_file_config(n_clicks, file_path):
            """Apply the new file configuration"""
            if not file_path or not file_path.strip():
                return (
                    html.Div(
                        [
                            html.I(className="fas fa-exclamation-triangle text-warning me-2"),
                            "No file path provided",
                        ],
                        className="text-warning",
                    ),
                    dash.no_update,
                )

            # Validate file exists
            if not os.path.exists(file_path):
                return (
                    html.Div(
                        [
                            html.I(className="fas fa-exclamation-circle text-danger me-2"),
                            f"File not found: {os.path.basename(file_path)}",
                        ],
                        className="text-danger",
                    ),
                    dash.no_update,
                )

            # Validate it's an XML file
            if not file_path.endswith(".xml"):
                return (
                    html.Div(
                        [
                            html.I(className="fas fa-exclamation-circle text-danger me-2"),
                            "File must be an XML file",
                        ],
                        className="text-danger",
                    ),
                    dash.no_update,
                )

            # Update config if available
            if self.config:
                try:
                    # Update the config parser
                    if not self.config.config_parser.has_section("files"):
                        self.config.config_parser.add_section("files")
                    self.config.config_parser.set("files", "gluematchcat_clusters", file_path)

                    # Save to config file in tmp directory
                    config_path = Path(self.config._config_file_used)
                    
                    # Determine the base config file (remove _temp if present)
                    if config_path.name.endswith("_temp.ini"):
                        base_stem = config_path.stem.replace("_temp", "")
                        # Get parent of current file, and if it's 'tmp', go one level up
                        if config_path.parent.name == "tmp":
                            config_parent = config_path.parent.parent
                        else:
                            config_parent = config_path.parent
                    else:
                        base_stem = config_path.stem
                        config_parent = config_path.parent
                    
                    # Always place temp config in tmp directory
                    tmp_dir = config_parent / "tmp"
                    tmp_dir.mkdir(exist_ok=True)
                    newconfigfile_path = str(tmp_dir / f"{base_stem}_temp.ini")
                    with open(newconfigfile_path, "w") as f:
                        self.config.config_parser.write(f)

                    # Clear ALL caches to force reload with new file
                    if self.data_loader:
                        # Clear in-memory cache
                        self.data_loader.data_cache.clear()
                        logger.info("Cleared in-memory data cache")

                        # Clear disk cache entries for merged catalog
                        disk_cache = getattr(self.data_loader, "disk_cache", None)
                        if disk_cache is not None:
                            # Entries are named merged_catalog_<algorithm>_<hash>
                            disk_cache.clear("merged_catalog")

                    return html.Div(
                        [
                            html.I(className="fas fa-check-circle text-success me-2"),
                            f"Configuration updated! Click 'Render' to reload data with: {os.path.basename(file_path)}",
                        ],
                        className="text-success",
                    ), os.path.basename(file_path)

                except Exception as e:
                    return (
                        html.Div(
                            [
                                html.I(className="fas fa-exclamation-circle text-danger me-2"),
                                f"Error updating config: {str(e)}",
                            ],
                            className="text-danger",
                        ),
                        dash.no_update,
                    )
            else:
                return html.Div(
                    [
                        html.I(className="fas fa-info-circle text-info me-2"),
                        "Config not available - changes will not persist",
                    ],
                    className="text-info",
                ), os.path.basename(file_path)

    # Helper functions

    # def _count_uploaded_id_entries(self, upload_contents, filename):
    #     """Count uploaded entries for txt/dat files or CSV values."""
    #     if not upload_contents or not filename:
    #         return 0

    #     _, content_string = upload_contents.split(",", 1)
    #     decoded_text = base64.b64decode(content_string).decode("utf-8", errors="ignore")
    #     suffix = Path(filename).suffix.lower()

    #     if suffix in {".txt", ".dat"}:
    #         return sum(1 for line in decoded_text.splitlines() if line.strip())

    #     if suffix == ".csv":
    #         reader = csv.reader(io.StringIO(decoded_text))
    #         return sum(1 for row in reader for value in row if str(value).strip())

    def _setup_status_toast_dismiss_callback(self):
        """Toggle button minimizes the status panel to a button; content stays mounted so it can
        be restored. The user's choice holds: a status arriving while minimized marks the button
        as unread instead of reopening the panel over the plot."""
        self.app.clientside_callback(
            """
            function(n_clicks, children, state) {
                const s = (state && typeof state === 'object')
                    ? state : {minimized: Boolean(state), unread: false};
                const trig = window.dash_clientside.callback_context.triggered[0].prop_id;
                if (trig.startsWith('status-info.')) {
                    if (!s.minimized || !children) {
                        return window.dash_clientside.no_update;
                    }
                    return {minimized: true, unread: true};
                }
                return {minimized: !s.minimized, unread: false};
            }
            """,
            Output("status-toast-minimized-store", "data"),
            [Input("status-info-toggle", "n_clicks"), Input("status-info", "children")],
            State("status-toast-minimized-store", "data"),
            prevent_initial_call=True,
        )

        self.app.clientside_callback(
            """
            function(state) {
                const s = (state && typeof state === 'object')
                    ? state : {minimized: Boolean(state), unread: false};
                let cls = 'status-toast-container';
                if (s.minimized) { cls += ' status-toast-minimized'; }
                if (s.minimized && s.unread) { cls += ' status-toast-has-update'; }
                const label = s.minimized
                    ? (s.unread ? 'Show status (updated)' : 'Show status')
                    : 'Hide status';
                return [cls, label, label, s.minimized ? 'false' : 'true'];
            }
            """,
            Output("status-toast-outer", "className"),
            Output("status-info-toggle", "aria-label"),
            Output("status-info-toggle", "title"),
            Output("status-info-toggle", "aria-expanded"),
            Input("status-toast-minimized-store", "data"),
        )

    def _setup_getting_started_callback(self):
        """Auto-open onboarding modal for first-time users (onboarding-seen-store persists in localStorage)."""
        self.app.clientside_callback(
            "function(seen) { return !seen; }",
            Output("getting-started-modal", "is_open"),
            Input("onboarding-seen-store", "data"),
        )

        self.app.clientside_callback(
            "function(n_clicks) { return n_clicks ? true : window.dash_clientside.no_update; }",
            Output("getting-started-modal", "is_open", allow_duplicate=True),
            Input("getting-started-open", "n_clicks"),
            prevent_initial_call=True,
        )

        self.app.clientside_callback(
            "function(c1, c2) { return (c1 || c2) ? [false, true] : [window.dash_clientside.no_update, window.dash_clientside.no_update]; }",
            [Output("getting-started-modal", "is_open", allow_duplicate=True),
             Output("onboarding-seen-store", "data")],
            [Input("getting-started-close", "n_clicks"), Input("getting-started-close-footer", "n_clicks")],
            prevent_initial_call=True,
        )

    def _setup_tutorial_tour_callback(self):
        """Guided tours (driver.js, lazy-loaded from CDN on first use).

        One engine for every tour: the quick overview, a detailed tour per sidebar
        section (from the Tutorial menu or the "?" next to a section header), and the
        full walkthrough (quick + every section). Step data lives in ui/tour_steps.py.
        Sections a tour needs are opened first and restored to their previous state
        when the tour closes; steps whose element is hidden are skipped.
        """
        triggers = ["tour-quick", "tour-full"] + [
            f"tour-section-{section}" for section in SECTION_ORDER
        ] + [f"{section}-tour" for section in SECTION_ORDER] + [f"tour-{key}" for key in EXTRA_TOURS]

        engine = """
            function() {
                var ctx = window.dash_clientside.callback_context;
                var NO_UPDATE = window.dash_clientside.no_update;
                if (!ctx.triggered.length || !ctx.triggered[0].value) { return NO_UPDATE; }

                var STEPS = __STEPS__;
                var ORDER = __ORDER__;
                var EXTRA = __EXTRA__;
                var trigger = ctx.triggered[0].prop_id.split('.')[0];

                var keys;
                if (trigger === 'tour-quick') { keys = ['quick']; }
                else if (trigger === 'tour-full') { keys = ['quick'].concat(ORDER, EXTRA); }
                else if (EXTRA.indexOf(trigger.replace(/^tour-/, '')) !== -1) { keys = [trigger.replace(/^tour-/, '')]; }
                else { keys = [trigger.replace(/^tour-section-/, '').replace(/-tour$/, '')]; }
                var sections = keys.filter(function(k) { return ORDER.indexOf(k) !== -1; });

                function isOpen(id) {
                    var c = document.getElementById(id + '-collapse');
                    return !!(c && c.classList.contains('show'));
                }
                function toggle(id) {
                    var t = document.getElementById(id + '-toggle');
                    if (t) { t.click(); }
                }
                function visible(selector) {
                    var el;
                    try { el = document.querySelector(selector); } catch (e) { return false; }
                    return !!(el && el.offsetParent !== null && el.getClientRects().length);
                }

                // Remember section states, open the ones this tour explains
                var before = {};
                ORDER.forEach(function(id) { before[id] = isOpen(id); });
                sections.forEach(function(id) { if (!isOpen(id)) { toggle(id); } });

                function start() {
                    var steps = [];
                    keys.forEach(function(k) { steps = steps.concat(STEPS[k] || []); });
                    steps = steps.filter(function(s) { return visible(s.element); }).map(function(s) {
                        return {element: s.element,
                                popover: {title: s.title, description: s.body, side: s.side || 'right'}};
                    });
                    if (!steps.length) { return; }
                    var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
                    var tour = window.driver.js.driver({
                        showProgress: true,
                        allowClose: true,
                        animate: !reduce,
                        smoothScroll: false,
                        popoverClass: 'cv-tour',
                        steps: steps,
                        // driver.js only scrolls the page; sidebar controls live in their own
                        // scroll area (with sticky header and Apply bar), so centre the
                        // element in its scroll container first, then re-measure
                        onHighlightStarted: function(el) {
                            if (el && el.scrollIntoView) {
                                el.scrollIntoView({block: 'center', inline: 'nearest', behavior: 'instant'});
                            }
                        },
                        onHighlighted: function(el, step, opts) {
                            setTimeout(function() { opts.driver.refresh(); }, 50);
                        },
                        onDestroyed: function() {
                            ORDER.forEach(function(id) {
                                if (isOpen(id) !== before[id]) { toggle(id); }
                            });
                        }
                    });
                    tour.drive();
                }

                // Give opening sections time to expand before measuring visibility
                function run() { setTimeout(start, sections.length ? 400 : 0); }

                if (!document.getElementById('driverjs-css')) {
                    var link = document.createElement('link');
                    link.id = 'driverjs-css'; link.rel = 'stylesheet';
                    link.href = 'https://cdn.jsdelivr.net/npm/driver.js@1/dist/driver.css';
                    document.head.appendChild(link);
                }
                if (!window.driver || !window.driver.js) {
                    if (!document.getElementById('driverjs-js')) {
                        var script = document.createElement('script');
                        script.id = 'driverjs-js';
                        script.src = 'https://cdn.jsdelivr.net/npm/driver.js@1/dist/driver.js.iife.js';
                        script.onload = run;
                        document.head.appendChild(script);
                    }
                    return NO_UPDATE;
                }

                run();
                return NO_UPDATE;
            }
        """.replace("__STEPS__", json.dumps(TOUR_STEPS)).replace("__ORDER__", json.dumps(SECTION_ORDER)).replace(
            "__EXTRA__", json.dumps(list(EXTRA_TOURS))
        )

        self.app.clientside_callback(
            engine,
            Output("tour-init-dummy", "children"),
            [Input(trigger, "n_clicks") for trigger in triggers],
            prevent_initial_call=True,
        )

    def _setup_view_mode_callbacks(self):
        """Clientside callbacks for switching between Standard (Plotly) and Aladin views."""

        # Toggle button clicks → update view-mode-store
        self.app.clientside_callback(
            """
            function(plotlyClicks, aladinClicks, globeClicks, currentMode) {
                const triggered = window.dash_clientside.callback_context.triggered;
                if (!triggered || triggered.length === 0) {
                    return window.dash_clientside.no_update;
                }
                const prop = triggered[0].prop_id;
                var next = window.dash_clientside.no_update;
                if (prop.includes('view-mode-plotly-btn')) next = 'plotly';
                if (prop.includes('view-mode-aladin-btn')) next = 'aladin';
                if (prop.includes('view-mode-globe-btn')) next = 'globe';
                if (next !== window.dash_clientside.no_update) {
                    try { fetch('/log', {method:'POST', body:'[view-toggle] ' + currentMode + ' → ' + next}); } catch(e) {}
                }
                return next;
            }
            """,
            Output("view-mode-store", "data"),
            [Input("view-mode-plotly-btn", "n_clicks"),
             Input("view-mode-aladin-btn", "n_clicks"),
             Input("view-mode-globe-btn", "n_clicks")],
            State("view-mode-store", "data"),
            prevent_initial_call=True,
        )

        # image-source-radio (in Mosaic sidebar) → view-mode-store
        self.app.clientside_callback(
            """
            function(radioVal) {
                if (radioVal === 'aladin') return 'aladin';
                if (radioVal === 'mosaic') return 'plotly';
                return window.dash_clientside.no_update;
            }
            """,
            Output("view-mode-store", "data", allow_duplicate=True),
            Input("image-source-radio", "value"),
            prevent_initial_call=True,
        )

        # view-mode-store → show/hide containers, button styles, mosaic controls, interval
        self.app.clientside_callback(
            """
            function(mode) {
                const isPlotly = mode === 'plotly';
                const isAladin = mode === 'aladin';
                const isGlobe = mode === 'globe';
                const plotlyStyle = {display: isPlotly ? 'block' : 'none'};
                const aladinStyle = {display: isAladin ? 'block' : 'none'};
                const globeStyle = {display: isGlobe ? 'block' : 'none', position: 'relative'};
                const plotlyOutline = !isPlotly;
                const aladinOutline = !isAladin;
                const globeOutline = !isGlobe;
                const aladinIntervalDisabled = !isAladin;
                // Mosaics only draw on the 2-D map
                const merControlsStyle = {display: (isAladin || isGlobe) ? 'none' : 'block'};
                const surveyDropdownStyle = {display: isAladin ? 'block' : 'none'};
                // Leave the image-source radio alone on the globe: setting it to 'mosaic'
                // would switch the view back to the 2-D map
                const radioVal = isGlobe ? window.dash_clientside.no_update
                                         : (isAladin ? 'aladin' : 'mosaic');
                // Show skeleton immediately when switching to Aladin; JS bridge hides it on init
                const skeletonStyle = isAladin
                    ? {display: 'flex', position: 'absolute', inset: '0', zIndex: '10', borderRadius: '8px'}
                    : {display: 'none'};
                // A graph drawn or updated while hidden can keep a 0x0 size: resize the one
                // now shown once the browser has laid it out
                var shownId = isGlobe ? 'sky-overview' : (isPlotly ? 'cluster-plot' : null);
                if (shownId && window.Plotly && window.Plotly.Plots) {
                    requestAnimationFrame(function() {
                        var host = document.getElementById(shownId);
                        var gd = host && (host.classList.contains('js-plotly-plot') ? host
                                          : host.querySelector('.js-plotly-plot'));
                        if (gd && gd._fullLayout) { try { window.Plotly.Plots.resize(gd); } catch (e) {} }
                    });
                }
                return [plotlyStyle, aladinStyle, plotlyOutline, aladinOutline,
                        aladinIntervalDisabled, merControlsStyle, surveyDropdownStyle, radioVal,
                        skeletonStyle, globeStyle, globeOutline];
            }
            """,
            [Output("plotly-view-container", "style"),
             Output("aladin-view-container", "style"),
             Output("view-mode-plotly-btn", "outline"),
             Output("view-mode-aladin-btn", "outline"),
             Output("aladin-click-poll-interval", "disabled"),
             Output("mer-mosaic-controls", "style"),
             Output("aladin-survey-dropdown", "style"),
             Output("image-source-radio", "value"),
             Output("aladin-skeleton", "style"),
             Output("globe-view-container", "style"),
             Output("view-mode-globe-btn", "outline")],
            Input("view-mode-store", "data"),
        )

        # Enable the Aladin button once the map is zoomed in to [view] aladin_enter_fov, show
        # the zoom cue, and build the Aladin overlay data. Clientside: zero server round-trip.
        # Reads cluster/CATRED directly from figure.data traces.
        self.app.clientside_callback(
            """
            function(relayoutData, viewMode, figure, survey, maskHipsPath, settings) {
                var NO_UPDATE = window.dash_clientside.no_update;
                var CUE_HIDDEN = [NO_UPDATE, 'aladin-zoom-cue', {display: 'none'}];
                if (!figure || !figure.layout) return [true, NO_UPDATE, NO_UPDATE].concat(CUE_HIDDEN);

                // Plotly 6 sends numpy arrays as typed binary ({dtype, bdata, shape});
                // the figure held by Dash keeps that form, so decode before indexing
                var TYPED = {f8: Float64Array, f4: Float32Array, i4: Int32Array, u4: Uint32Array,
                             i2: Int16Array, u2: Uint16Array, i1: Int8Array, u1: Uint8Array,
                             u1c: Uint8ClampedArray};
                function arr(v) {
                    if (v == null) return [];
                    if (Array.isArray(v) || ArrayBuffer.isView(v)) return v;
                    if (typeof v === 'object' && typeof v.bdata === 'string' && TYPED[v.dtype]) {
                        var bin = atob(v.bdata);
                        var bytes = new Uint8Array(bin.length);
                        for (var b = 0; b < bin.length; b++) bytes[b] = bin.charCodeAt(b);
                        return new TYPED[v.dtype](bytes.buffer);
                    }
                    return [];
                }
                // 1-D customdata is the cluster ID (2-D customdata: no per-point ID)
                function ids(v) {
                    var shape = (v && typeof v === 'object' && v.shape != null) ? String(v.shape) : '';
                    if (shape.indexOf(',') >= 0) return [];
                    var a = arr(v);
                    return (a.length && !Array.isArray(a[0])) ? a : [];
                }

                // Resolve viewport: prefer relayoutData values, fall back to figure layout
                var raMin, raMax, decMin, decMax;
                if (relayoutData) {
                    if ('xaxis.range[0]' in relayoutData) {
                        raMin = relayoutData['xaxis.range[0]']; raMax = relayoutData['xaxis.range[1]'];
                        decMin = relayoutData['yaxis.range[0]']; decMax = relayoutData['yaxis.range[1]'];
                    } else if (relayoutData['xaxis.range']) {
                        raMin = relayoutData['xaxis.range'][0]; raMax = relayoutData['xaxis.range'][1];
                        decMin = relayoutData['yaxis.range'][0]; decMax = relayoutData['yaxis.range'][1];
                    }
                }
                if (raMin == null) {
                    var layout = figure.layout;
                    var xr = (layout.xaxis || {}).range;
                    var yr = (layout.yaxis || {}).range;
                    if (!xr || !yr) return [true, NO_UPDATE, NO_UPDATE].concat(CUE_HIDDEN);
                    raMin = xr[0]; raMax = xr[1]; decMin = yr[0]; decMax = yr[1];
                }
                var tmp;
                if (raMin > raMax) { tmp = raMin; raMin = raMax; raMax = tmp; }
                if (decMin > decMax) { tmp = decMin; decMin = decMax; decMax = tmp; }

                var raCtr = (raMin + raMax) / 2.0;
                var decCtr = (decMin + decMax) / 2.0;
                // Angular size of the view: 1° of RA spans cos(dec)° of sky (the plot is
                // drawn with the same scale ratio)
                var cosD = Math.cos(decCtr * Math.PI / 180.0);
                var fovW = Math.abs(raMax - raMin) * cosD;
                var fovH = Math.abs(decMax - decMin);
                var fov = Math.max(fovW, fovH);
                var fov2 = fov * 2.0;

                // Count clusters in viewport and collect all within 2×FOV for Aladin
                var count = 0;
                var clusterPts = [];  // {ra, dec, name}
                var catredPts = [];
                // Galaxy catalogs and their CATRED matches, one Aladin layer each (trace meta)
                var galaxyLayers = {};
                var maskPolygons = [];  // [[ra,dec], ...] per polygon segment (kept for legacy)
                var maskMocPixels = [];  // flat int array of HEALPix pixel IDs (order 14)
                var membersPts = [];

                (figure.data || []).forEach(function(trace) {
                    var name = (trace.name || '');
                    var isCatred = name.indexOf('CATRED') === 0;
                    var meta = trace.meta || {};
                    if (meta.outline) return;  // white outline under cluster markers (map only)
                    if (meta.links) return;  // cluster-catalog match lines (map only)
                    var isGalaxyCatalog = meta.kind === 'catalog' || meta.kind === 'catalog_match';
                    // Modal mask cutout traces carry a 'Cutout ' prefix (CUTOUT_MASK_PREFIX)
                    var maskName = name.indexOf('Cutout ') === 0 ? name.slice(7) : name;
                    var isMask = maskName.indexOf('Mask overlay') === 0 || maskName.indexOf('Inverted mask overlay') === 0;
                    var isMembers = name.indexOf('Members (ID') === 0;
                    var isCluster = !isCatred && !isMask && !isMembers && !isGalaxyCatalog && (
                        name.indexOf('Merged') >= 0 || name.indexOf('PZWAV') >= 0 || name.indexOf('AMICO') >= 0
                    );
                    // Exclude glow halos (no cluster-count suffix and contain 'near CATRED')
                    if (isCluster && name.indexOf('in CATRED region') >= 0) isCluster = false;
                    if (isCluster && name.indexOf('near CATRED') >= 0 && name.indexOf(' clusters') < 0) isCluster = false;

                    var xs = arr(trace.x);
                    var ys = arr(trace.y);
                    var texts = Array.isArray(trace.text) ? trace.text : [];
                    var cids = isCluster ? ids(trace.customdata) : [];

                    if (isCluster) {
                        for (var i = 0; i < xs.length; i++) {
                            var ra = xs[i], dec = ys[i];
                            if (ra == null || dec == null) continue;
                            // Count clusters strictly in viewport
                            if (ra >= raMin && ra <= raMax && dec >= decMin && dec <= decMax) count++;
                            // Collect all within 2×FOV for Aladin overlay
                            var dra = (ra - raCtr) * cosD;
                            var ddec = dec - decCtr;
                            if (Math.sqrt(dra*dra + ddec*ddec) <= fov2) {
                                var lbl = (typeof texts[i] === 'string') ? texts[i]
                                        : (cids[i] != null && isFinite(cids[i]) ? 'ID ' + Math.round(cids[i]) : '');
                                clusterPts.push({ra: ra, dec: dec, name: lbl});
                            }
                        }
                    } else if (isCatred) {
                        for (var i = 0; i < xs.length; i++) {
                            var ra = xs[i], dec = ys[i];
                            if (ra == null || dec == null) continue;
                            var dra = (ra - raCtr) * cosD;
                            var ddec = dec - decCtr;
                            if (Math.sqrt(dra*dra + ddec*ddec) <= fov2) {
                                catredPts.push({ra: ra, dec: dec, name: 'CATRED'});
                            }
                        }
                    } else if (isGalaxyCatalog) {
                        var layerKey = meta.kind + ':' + meta.catalog_id;
                        var layer = galaxyLayers[layerKey] || (galaxyLayers[layerKey] = {
                            name: meta.label || name, color: meta.color || '#ff8800',
                            symbol: meta.symbol || 'diamond', size: meta.size || 7,
                            opacity: meta.opacity != null ? meta.opacity : 1, pts: []
                        });
                        for (var i = 0; i < xs.length; i++) {
                            var ra = xs[i], dec = ys[i];
                            if (ra == null || dec == null) continue;
                            var dra = (ra - raCtr) * cosD;
                            var ddec = dec - decCtr;
                            if (Math.sqrt(dra*dra + ddec*ddec) <= fov2) {
                                layer.pts.push({ra: ra, dec: dec, name: layer.name});
                            }
                        }
                    } else if (isMask) {
                        // Split null-separated polygon segments
                        var poly = [];
                        for (var i = 0; i < xs.length; i++) {
                            if (xs[i] == null || Number.isNaN(xs[i])) {
                                if (poly.length > 1) maskPolygons.push(poly);
                                poly = [];
                            } else {
                                poly.push([xs[i], ys[i]]);
                            }
                        }
                        if (poly.length > 1) maskPolygons.push(poly);
                    } else if (maskName.indexOf('Mask aladin moc') === 0 || maskName.indexOf('Inverted mask aladin moc') === 0) {
                        // Invisible trace carrying comma-separated HEALPix pixel IDs
                        var txt = (typeof trace.text === 'string') ? trace.text : '';
                        if (txt) {
                            txt.split(',').forEach(function(s) {
                                var id = parseInt(s, 10);
                                if (!isNaN(id)) maskMocPixels.push(id);
                            });
                        }
                    } else if (isMembers) {
                        for (var i = 0; i < xs.length; i++) {
                            var ra = xs[i], dec = ys[i];
                            if (ra == null || dec == null) continue;
                            var dra = (ra - raCtr) * cosD;
                            var ddec = dec - decCtr;
                            if (Math.sqrt(dra*dra + ddec*ddec) <= fov2) {
                                var lbl = (typeof texts[i] === 'string') ? texts[i] : '';
                                membersPts.push({ra: ra, dec: dec, name: lbl});
                            }
                        }
                    }
                });

                // Aladin opens on the map's own centre and width, so any view narrow enough
                // works, with or without clusters in it (cue helper: ui/cluster_context_menu.js)
                var threshold = (settings && settings.aladin_enter_fov) || 0.25;
                var cue = window.cvAladinCue ? window.cvAladinCue(fov, threshold)
                        : {state: fov <= threshold * 1.001 ? 'available' : 'hidden', text: '', progress: 1};
                var disabled = cue.state !== 'available';
                var cueOut = cue.state === 'hidden' ? CUE_HIDDEN : [
                    cue.text,
                    'aladin-zoom-cue is-' + cue.state,
                    {'--cue-progress': String(cue.progress)}
                ];
                var radioOptions = [
                    {label: ' MER Mosaic', value: 'mosaic'},
                    {label: ' Aladin Sky', value: 'aladin', disabled: disabled}
                ];

                // Build overlay for Aladin (pre-computed, no server needed)
                var overlayData = {
                    clusters: clusterPts,
                    catred: catredPts,
                    galaxy_catalogs: Object.keys(galaxyLayers).map(function(k) { return galaxyLayers[k]; }),
                    mask_polygons: maskPolygons,
                    mask_moc_pixels: maskMocPixels,
                    mask_hips_path: maskHipsPath || null,
                    members: membersPts,
                    viewport: {ra: raCtr, dec: decCtr, fov: fov, fov_w: fovW, fov_h: fovH},
                    survey: survey || 'P/DESI-Legacy-Surveys/DR10/color'
                };

                return [disabled, radioOptions, overlayData].concat(cueOut);
            }
            """,
            [Output("view-mode-aladin-btn", "disabled"),
             Output("image-source-radio", "options"),
             Output("aladin-overlay-data-store", "data"),
             Output("aladin-zoom-cue", "children"),
             Output("aladin-zoom-cue", "className"),
             Output("aladin-zoom-cue", "style")],
            [Input("cluster-plot", "relayoutData"),
             Input("view-mode-store", "data")],
            [State("cluster-plot", "figure"),
             State("aladin-survey-dropdown", "value"),
             State("mask-hips-path-store", "data"),
             State("sky-view-settings", "data")],
            prevent_initial_call=False,
        )

        # The zoom cue, once it says the Aladin view is available, opens it like the button
        self.app.clientside_callback(
            """
            function(n) {
                var btn = document.getElementById('view-mode-aladin-btn');
                if (n && btn && !btn.disabled) btn.click();
                return window.dash_clientside.no_update;
            }
            """,
            Output("aladin-zoom-cue", "title"),
            Input("aladin-zoom-cue", "n_clicks"),
            prevent_initial_call=True,
        )

        # Mirror the stores the right-click cluster menu reads into window globals
        # (ui/cluster_context_menu.js keeps no Dash state of its own)
        self.app.clientside_callback(
            """
            function(tagged, settings, browseOn) {
                window.cvTaggedClusters = Array.isArray(tagged) ? tagged : [];
                window.cvViewSettings = settings || {};
                // j / l step through the browse table only while Browse is on
                window.cvBrowseOn = !!browseOn;
                return window.dash_clientside.no_update;
            }
            """,
            Output("cluster-context-mirror", "data"),
            Input("tagged-clusters-store", "data"),
            Input("sky-view-settings", "data"),
            Input("browse-mode-switch", "value"),
        )

        # Browse switch -> the cluster table below the map. The map keeps its height
        # (the page scrolls); resize it once the panel is laid out in case a scrollbar
        # appeared and narrowed the column.
        self.app.clientside_callback(
            """
            function(on) {
                var gd = null;
                var host = document.getElementById('cluster-plot');
                if (host) gd = host.classList.contains('js-plotly-plot') ? host
                               : host.querySelector('.js-plotly-plot');
                if (gd && window.Plotly && window.Plotly.Plots) {
                    requestAnimationFrame(function() {
                        if (gd._fullLayout && gd.offsetParent !== null) {
                            try { window.Plotly.Plots.resize(gd); } catch (e) {}
                        }
                    });
                }
                return [{display: on ? 'block' : 'none'},
                        on ? 'browse-panel is-open' : 'browse-panel'];
            }
            """,
            Output("browse-panel", "style"),
            Output("browse-panel", "className"),
            Input("browse-mode-switch", "value"),
        )

        # Browse: show the cluster the server picked (a row, the arrows or j / l) in the
        # current view (ui/cluster_context_menu.js window.cvBrowseFocus)
        self.app.clientside_callback(
            """
            function(focus, viewMode) {
                var NU = window.dash_clientside.no_update;
                if (!focus || focus.ra == null || focus.dec == null) return NU;
                var ra = Number(focus.ra), dec = Number(focus.dec);
                if (!isFinite(ra) || !isFinite(dec) || !window.cvBrowseFocus) return NU;
                window.cvBrowseFocus(ra, dec, viewMode);
                return focus.ts != null ? focus.ts : Date.now();
            }
            """,
            Output("browse-focus-done", "data"),
            Input("browse-focus-store", "data"),
            State("view-mode-store", "data"),
            prevent_initial_call=True,
        )

        # Populate mask-hips-path-store: convert filesystem path → HTTP URL served by Flask.
        mask_hips_url = hips_url(self.config, "mask")

        @self.app.callback(
            Output("mask-hips-path-store", "data"),
            Input("aladin-preload-interval", "n_intervals"),
            prevent_initial_call=False,
        )
        def _init_mask_hips_path_store(_n):
            return mask_hips_url

        # Offer the local MER colour HiPS (served at /hips/rgb) in the survey dropdown and
        # make it the default on page load; the later interval tick keeps the user's choice.
        has_color_hips = hips_url(self.config, "rgb") is not None

        @self.app.callback(
            Output("aladin-survey-dropdown", "options"),
            Output("aladin-survey-dropdown", "value"),
            Input("aladin-preload-interval", "n_intervals"),
            prevent_initial_call=False,
        )
        def _init_aladin_survey_options(n):
            if not has_color_hips:
                return dash.no_update, dash.no_update
            value = dash.no_update if n else COLOR_HIPS_OPTION["value"]
            return ALADIN_SURVEY_OPTIONS + [COLOR_HIPS_OPTION], value

        # Aladin Lite comes from a pinned npm build on jsDelivr (an ES module with the CSS
        # bundled): the CDS "latest" URL hangs the view whenever the CDS servers are down.
        load_aladin_js = """
                function loadAladin() {
                    if (!window._aladinReady) {
                        var timeout = new Promise(function(_, reject) {
                            setTimeout(function() { reject('timed out after 20 s'); }, 20000);
                        });
                        window._aladinReady = Promise.race([
                            import('https://cdn.jsdelivr.net/npm/aladin-lite@3.8.2/dist/aladin.js'),
                            timeout
                        ]).then(function(m) { window.A = m.default; return window.A; })
                          .catch(function(e) { window._aladinReady = null; throw e; });
                    }
                    return window._aladinReady;
                }
        """

        # Aladin Lite JS bridge: lazy-load CDN, init viewer, push catalog overlays.
        # Mask is added as a HiPS overlay image layer (no server data needed).
        self.app.clientside_callback(
            """
            function(overlayData, viewMode) {
                function dbg(msg) {
                    try { fetch('/log', {method:'POST', body: '[aladin-bridge] ' + msg}); } catch(e) {}
                }
                // Replace the "Loading sky view..." text so a failed start is visible
                function showAladinError(msg) {
                    clearTimeout(window._aladinWatchdog);
                    dbg('error: ' + msg);
                    console.error('[Aladin] ' + msg);
                    var lbl = document.querySelector('#aladin-skeleton .skeleton-label');
                    if (lbl) lbl.textContent = msg;
                }
                // Watchdog: if the skeleton is still up after 25 s, say which step never finished
                if (viewMode === 'aladin') {
                    if (!window._aladinInstance) window._aladinStage = 'waiting for overlay data';
                    clearTimeout(window._aladinWatchdog);
                    window._aladinWatchdog = setTimeout(function() {
                        var sk = document.getElementById('aladin-skeleton');
                        if (sk && sk.style.display !== 'none') {
                            showAladinError('Aladin view did not start (stuck: ' + (window._aladinStage || 'unknown') + ')');
                        }
                    }, 25000);
                }
                if (!overlayData) { dbg('skip: no overlayData, viewMode=' + viewMode); return window.dash_clientside.no_update; }
                // Only render when Aladin mode is active.
                if (viewMode !== 'aladin') { dbg('skip: viewMode=' + viewMode); return window.dash_clientside.no_update; }

                // If the view-mode-store triggered this callback (user switched to Aladin),
                // clear the dedup fingerprint so re-entry always forces a full re-init even
                // when the viewport/survey hasn't changed since the last Aladin visit.
                var triggered = window.dash_clientside.callback_context.triggered || [];
                var modeTriggered = triggered.some(function(t) {
                    return t.prop_id.indexOf('view-mode-store') >= 0;
                });
                dbg('FIRED viewMode=' + viewMode + ' modeTriggered=' + modeTriggered + ' lastFp=' + (window._aladinLastFp||'null') + ' hasInstance=' + !!window._aladinInstance);
                if (modeTriggered) {
                    dbg('clearing _aladinLastFp (mode switch)');
                    window._aladinLastFp = null;
                }

                function doAladinInit(data) {
                    var vp  = data.viewport || {};
                    var ra  = vp.ra  != null ? vp.ra  : 180.0;
                    var dec = vp.dec != null ? vp.dec : 0.0;
                    var fov = vp.fov != null ? vp.fov : 1.0;
                    // Aladin's fov is the width of its view: widen it just enough that the
                    // standard view's box fits in the Aladin div's shape
                    if (vp.fov_w != null && vp.fov_h != null) {
                        var aEl = document.getElementById('aladin-div');
                        var aspect = (aEl && aEl.offsetHeight) ? aEl.offsetWidth / aEl.offsetHeight : 1.0;
                        fov = Math.max(vp.fov_w, vp.fov_h * aspect);
                    }
                    var survey = data.survey || 'P/DESI-Legacy-Surveys/DR10/color';
                    // Local HiPS served by this app (e.g. /hips/rgb): Aladin needs a full URL,
                    // and a named layer so its stack shows a title instead of the URL
                    function surveyLayer() {
                        if (survey.charAt(0) !== '/') return survey;
                        return A.imageHiPS(window.location.origin + survey, {name: 'Euclid MER colour'});
                    }

                    function setupCatalogs(aladin) {
                        // Overlay registry: track references for explicit removal
                        window._aladinOverlays = window._aladinOverlays || {
                            maskHips: null, maskMoc: null, catalogs: []
                        };
                        var reg = window._aladinOverlays;

                        // Remove previously tracked catalogs
                        reg.catalogs.forEach(function(cat) {
                            try { aladin.removeLayer(cat); } catch(e) {}
                        });
                        reg.catalogs = [];

                        // Remove previously tracked MOC
                        if (reg.maskMoc) {
                            try { aladin.removeLayer(reg.maskMoc); } catch(e) {}
                            reg.maskMoc = null;
                        }

                        // Hide skeleton
                        var sk = document.getElementById('aladin-skeleton');
                        if (sk) sk.style.display = 'none';

                        // Mask overlay: HiPS image layer (priority) or MOC fallback
                        if (data.mask_hips_path && !reg.maskHips) {
                            try {
                                var hipsLayer = A.imageHiPS(data.mask_hips_path, {name: 'Mask HiPS', opacity: 0.5});
                                aladin.addNewImageLayer(hipsLayer);
                                reg.maskHips = hipsLayer;
                            } catch(e) { console.warn('[Aladin] HiPS mask layer failed:', e); }
                        } else if (!data.mask_hips_path && data.mask_moc_pixels && data.mask_moc_pixels.length > 0) {
                            try {
                                var mocData = {};
                                mocData['14'] = data.mask_moc_pixels;
                                var moc = A.MOCFromJSON(mocData, {
                                    name: 'Mask MOC',
                                    color: 'white',
                                    opacity: 0.5,
                                    fill: true,
                                    fillColor: 'white'
                                });
                                aladin.addMOC(moc);
                                reg.maskMoc = moc;
                            } catch(e) { console.warn('[Aladin] MOC mask overlay failed:', e); }
                        }

                        // Build source arrays
                        var pzwavSrcs = [], amicoSrcs = [];
                        (data.clusters || []).forEach(function(r) {
                            var name = (r.name || '').toUpperCase();
                            var src = A.source(r.ra, r.dec, {name: r.name || ''});
                            if (name.indexOf('AMICO') >= 0) { amicoSrcs.push(src); }
                            else { pzwavSrcs.push(src); }
                        });
                        var catredSrcs = (data.catred || []).map(function(r) {
                            return A.source(r.ra, r.dec, {name: r.name || 'CATRED'});
                        });
                        var membersSrcs = (data.members || []).map(function(r) {
                            return A.source(r.ra, r.dec, {name: r.name || 'Member'});
                        });

                        // Only add catalogs that have data (avoids empty entries in stack)
                        if (pzwavSrcs.length) {
                            var pzwavCat = A.catalog({name: 'PZWAV Clusters', color: '#ff6600', shape: 'x', sourceSize: 14});
                            pzwavCat.addSources(pzwavSrcs);
                            aladin.addCatalog(pzwavCat);
                            reg.catalogs.push(pzwavCat);
                        }
                        if (amicoSrcs.length) {
                            var amicoCat = A.catalog({name: 'AMICO Clusters', color: '#ff6600', shape: 'cross', sourceSize: 14});
                            amicoCat.addSources(amicoSrcs);
                            aladin.addCatalog(amicoCat);
                            reg.catalogs.push(amicoCat);
                        }
                        if (catredSrcs.length) {
                            var catredCat = A.catalog({name: 'CATRED', color: '#00ffff', shape: 'circle', sourceSize: 8});
                            catredCat.addSources(catredSrcs);
                            aladin.addCatalog(catredCat);
                            reg.catalogs.push(catredCat);
                        }
                        // Galaxy catalog markers drawn as on the sky map (catalog_traces.marker_style):
                        // same Plotly shape, size and colour; filled shapes get a black edge,
                        // open ("-open") shapes are outlines in the colour
                        var markerCanvas = function(symbol, size, color, opacity) {
                            var open = /-open$/.test(symbol);
                            var base = symbol.replace(/-open$/, '');
                            var r = size / 2;
                            var dim = Math.ceil(2 * r * 1.4 + 4);
                            var canvas = document.createElement('canvas');
                            canvas.width = canvas.height = dim;
                            var ctx = canvas.getContext('2d'), m = dim / 2;
                            ctx.globalAlpha = opacity;
                            var poly = function(pts) {
                                ctx.beginPath();
                                pts.forEach(function(p, i) {
                                    if (i) { ctx.lineTo(m + p[0], m + p[1]); } else { ctx.moveTo(m + p[0], m + p[1]); }
                                });
                                ctx.closePath();
                            };
                            var ring = function(outer, inner, n) {  // star (inner < outer) or polygon
                                var pts = [];
                                for (var i = 0; i < 2 * n; i++) {
                                    var a = -Math.PI / 2 + i * Math.PI / n, rr = (i % 2) ? inner : outer;
                                    pts.push([rr * Math.cos(a), rr * Math.sin(a)]);
                                }
                                return pts;
                            };
                            var rc = r * 0.4, rp = r * 1.2, t = r * 2 / Math.sqrt(3);
                            var plus = [[rp, rc], [rc, rc], [rc, rp], [-rc, rp], [-rc, rc], [-rp, rc],
                                        [-rp, -rc], [-rc, -rc], [-rc, -rp], [rc, -rp], [rc, -rc], [rp, -rc]];
                            if (base === 'circle') { ctx.beginPath(); ctx.arc(m, m, r, 0, 2 * Math.PI); }
                            else if (base === 'square') { poly([[-r, -r], [r, -r], [r, r], [-r, r]]); }
                            else if (base === 'triangle-up') { poly([[-t, r / 2], [t, r / 2], [0, -r]]); }
                            else if (base === 'triangle-down') { poly([[-t, -r / 2], [t, -r / 2], [0, r]]); }
                            else if (base === 'star') { poly(ring(r * 1.3, r * 0.52, 5)); }
                            else if (base === 'hexagon') { var h = r * 1.05; poly(ring(h, h, 3)); }
                            else if (base === 'cross') { poly(plus); }
                            else if (base === 'x') {
                                poly(plus.map(function(p) { return [(p[0] - p[1]) / Math.SQRT2, (p[0] + p[1]) / Math.SQRT2]; }));
                            }
                            else { var d = r * 1.3; poly([[0, -d], [d, 0], [0, d], [-d, 0]]); }  // diamond
                            if (open) {
                                ctx.lineWidth = 1.5; ctx.strokeStyle = color; ctx.stroke();
                            } else {
                                ctx.fillStyle = color; ctx.fill();
                                ctx.lineWidth = 1; ctx.strokeStyle = 'black'; ctx.stroke();
                            }
                            return canvas;
                        };
                        (data.galaxy_catalogs || []).forEach(function(layer) {
                            if (!layer.pts || !layer.pts.length) return;
                            var shape = markerCanvas(layer.symbol, layer.size, layer.color,
                                                     layer.opacity != null ? layer.opacity : 1);
                            var cat = A.catalog({name: layer.name, color: layer.color, shape: shape,
                                                 sourceSize: shape.width});
                            cat.addSources(layer.pts.map(function(r) {
                                return A.source(r.ra, r.dec, {name: r.name});
                            }));
                            aladin.addCatalog(cat);
                            reg.catalogs.push(cat);
                        });
                        if (membersSrcs.length) {
                            var membersCat = A.catalog({name: 'Members', color: '#FFD700', shape: 'rhomb', sourceSize: 10});
                            membersCat.addSources(membersSrcs);
                            aladin.addCatalog(membersCat);
                            reg.catalogs.push(membersCat);
                        }
                    }

                    var doInit = function() {
                        // Dedup: skip re-render if viewport+survey unchanged (double-fire guard)
                        var fp = ra.toFixed(4) + ',' + dec.toFixed(4) + ',' + fov.toFixed(4) + ',' + survey;
                        dbg('doInit fp=' + fp + ' lastFp=' + (window._aladinLastFp||'null') + ' hasInstance=' + !!window._aladinInstance);
                        if (fp === window._aladinLastFp) {
                            dbg('DEDUP SKIP: fp unchanged');
                            return;
                        }
                        window._aladinLastFp = fp;

                        if (window._aladinInstance) {
                            dbg('re-using existing instance: gotoRaDec+setupCatalogs');
                            window._aladinInstance.gotoRaDec(ra, dec);
                            window._aladinInstance.setFov(fov);
                            window._aladinInstance.setImageSurvey(surveyLayer());
                            clearTimeout(window._setupCatalogsTimer);
                            window._setupCatalogsTimer = setTimeout(function() { setupCatalogs(window._aladinInstance); }, 50);
                        } else {
                            dbg('first init: waiting for #aladin-div to be sized');
                            // Wait for #aladin-div to be visible and sized before init
                            // (Aladin v3 reads canvas size at creation; div hidden = blank)
                            var attempts = 0;
                            function tryInit() {
                                var divEl = document.getElementById('aladin-div');
                                if (!divEl || divEl.offsetWidth === 0 || divEl.offsetHeight === 0) {
                                    if (attempts++ < 40) { setTimeout(tryInit, 50); }
                                    else {
                                        window._aladinLastFp = null;
                                        showAladinError('Aladin view has no size; switch view and back');
                                    }
                                    return;
                                }
                                var inst;
                                try {
                                    inst = A.aladin('#aladin-div', {
                                    target: ra + ' ' + dec,
                                    fov: fov,
                                    survey: surveyLayer(),
                                    cooFrame: 'ICRSd',
                                    showReticle: false,
                                    showZoomControl: false,
                                    showLayersControl: true,
                                    showFrame: false,
                                    showGotoControl: false,
                                    showShareControl: false,
                                    showProjectionControl: false
                                    });
                                } catch(e) {
                                    window._aladinLastFp = null;
                                    showAladinError('Aladin Lite failed to start: ' + e);
                                    return;
                                }
                                window._aladinInstance = inst;

                                // Mask polygons are rendered via setupCatalogs from figure.data (no CDN needed)

                                // Click bridge
                                try {
                                    inst.on('objectsSelected', function(objs) {
                                        if (objs && objs.length > 0) {
                                            var o = objs[0];
                                            window._aladinPendingClick = {
                                                ra: o.ra, dec: o.dec,
                                                name: (o.data && o.data.name) ? o.data.name : '',
                                                timestamp: Date.now()
                                            };
                                        }
                                    });
                                } catch(e) {}

                                window._aladinStage = 'adding catalogs';
                                clearTimeout(window._setupCatalogsTimer);
                                window._setupCatalogsTimer = setTimeout(function() { setupCatalogs(inst); }, 50);
                            }
                            window._aladinStage = 'waiting for the view to get a size';
                            tryInit();
                        }
                    };

                    window._aladinStage = 'starting Aladin Lite (A.init)';
                    if (typeof A !== 'undefined' && A.init && typeof A.init.then === 'function') {
                        A.init.then(doInit).catch(function(e) {
                            window._aladinLastFp = null;
                            showAladinError('Aladin Lite failed to start: ' + e);
                        });
                    } else if (typeof A !== 'undefined') {
                        doInit();
                    }
                }

                if (typeof A !== 'undefined') {
                    doAladinInit(overlayData);
                    return window.dash_clientside.no_update;
                }

                // Lazy-load Aladin Lite on first call; init once with the latest data
                /*LOAD_ALADIN*/
                window._aladinPendingData = overlayData;
                window._aladinStage = 'downloading Aladin Lite from jsDelivr';
                if (!window._aladinInitQueued) {
                    window._aladinInitQueued = true;
                    loadAladin().then(function() {
                        window._aladinInitQueued = false;
                        doAladinInit(window._aladinPendingData);
                    }).catch(function(e) {
                        window._aladinInitQueued = false;
                        showAladinError('Could not load Aladin Lite (' + e + ')');
                    });
                }
                return window.dash_clientside.no_update;
            }
            """.replace("/*LOAD_ALADIN*/", load_aladin_js),
            Output("aladin-init-dummy", "children"),
            [Input("aladin-overlay-data-store", "data"),
             Input("view-mode-store", "data")],
            prevent_initial_call=True,
        )

        # When Aladin survey dropdown changes, update the live instance survey
        self.app.clientside_callback(
            """
            function(survey) {
                if (survey && window._aladinInstance) {
                    if (survey.charAt(0) === '/') {
                        survey = A.imageHiPS(window.location.origin + survey, {name: 'Euclid MER colour'});
                    }
                    window._aladinInstance.setImageSurvey(survey);
                }
                return window.dash_clientside.no_update;
            }
            """,
            Output("aladin-init-dummy", "children", allow_duplicate=True),
            Input("aladin-survey-dropdown", "value"),
            prevent_initial_call=True,
        )

        # Aladin click poll: dcc.Interval → aladin-click-store
        self.app.clientside_callback(
            """
            function(n) {
                if (window._aladinPendingClick) {
                    var data = window._aladinPendingClick;
                    window._aladinPendingClick = null;
                    return data;
                }
                return window.dash_clientside.no_update;
            }
            """,
            Output("aladin-click-store", "data"),
            Input("aladin-click-poll-interval", "n_intervals"),
            prevent_initial_call=True,
        )

        # Pre-fetch Aladin CDN assets ~3s after page load, then pre-init hidden instance
        self.app.clientside_callback(
            """
            function(n) {
                function maybePreInit() {
                    if (window._aladinInstance) return;
                    var divEl = document.getElementById('aladin-div');
                    if (!divEl || divEl.offsetWidth === 0 || divEl.offsetHeight === 0) return;
                    try {
                        var doPreInit = function() {
                            if (window._aladinInstance) return;
                            var inst = A.aladin('#aladin-div', {
                                target: '180 0', fov: 1.0,
                                survey: 'P/DESI-Legacy-Surveys/DR10/color',
                                cooFrame: 'ICRSd',
                                showReticle: false, showZoomControl: false,
                                showLayersControl: true, showFrame: false,
                                showGotoControl: false, showShareControl: false,
                                showProjectionControl: false
                            });
                            window._aladinInstance = inst;
                        };
                        if (typeof A !== 'undefined' && A.init && typeof A.init.then === 'function') {
                            A.init.then(doPreInit).catch(function() {});
                        } else if (typeof A !== 'undefined') {
                            doPreInit();
                        }
                    } catch(e) {}
                }
                /*LOAD_ALADIN*/
                loadAladin().then(function() { setTimeout(maybePreInit, 200); }).catch(function() {});
                return window.dash_clientside.no_update;
            }
            """.replace("/*LOAD_ALADIN*/", load_aladin_js),
            Output("aladin-init-dummy", "children", allow_duplicate=True),
            Input("aladin-preload-interval", "n_intervals"),
            prevent_initial_call=True,
        )

        # Disable mosaic cutout button when in ESA Sky or Aladin mode
        self.app.clientside_callback(
            """
            function(mode) {
                const disabled = mode === 'aladin';
                return [disabled, disabled];
            }
            """,
            [Output("tab-cutout-button", "disabled"),
             Output("tab-generate-cutout", "disabled")],
            Input("view-mode-store", "data"),
        )

        # Handle richness filter mode switch (ZP vs RS) - show/hide appropriate filter
        self.app.clientside_callback(
            """
            function(selectedValue) {
                // Return appropriate styles to show/hide components based on selection
                if (selectedValue === 'zp') {
                    return [{display: 'block'}, {display: 'none'}, {display: 'none'}];
                } else if (selectedValue === 'rs') {
                    return [{display: 'none'}, {display: 'block'}, {display: 'none'}];
                } else {
                    // None selection
                    return [{display: 'none'}, {display: 'none'}, {display: 'block'}];
                }
            }
            """,
            [
                Output("richness-zp-container", "style"),
                Output("richness-rs-container", "style"),
                Output("richness-none-container", "style")
            ],
            Input("richness-mode-radio", "value"),
        )


    #     return 0