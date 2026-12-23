/*
 * Galaxy z histogram (PHZ Analysis > Galaxy z), injected into the page by
 * src/cluster_dash_app.py.
 *
 * Histogram of PHZ_MEDIAN for the galaxies on the map in the current view: the CATRED
 * MER-tile render, the CATRED box around a cluster and the members of a cluster, one
 * overlaid histogram per set. These traces carry their per-point PHZ_MEDIAN in
 * trace.meta.phz_median (trace_registry.phz_meta). The selected cluster's Z_CLUSTER is a
 * dashed line; with no cluster selected there is no line.
 *
 * Built in the browser from the live map, so it follows pans, zooms and legend toggles
 * (which never reach the figure prop) without a server round trip.
 *
 * - window.cvGalaxyZ.collectSeries(data, xRange, yRange): [{label, kind, color, values}]
 * - window.cvGalaxyZ.buildFigure(series, record, nbins, logY, viewLabel): Plotly figure
 * - window.cvGalaxyZ.refresh(record, nbins, logY): redraws phz-galaxy-z-plot from the map
 */
(function () {
    'use strict';

    var Z_LINE_COLOR = '#b5482c';
    var INK = '#1d2127';
    var MUTED = '#59616b';
    var GRID = '#e6e9ee';
    var KIND_COLORS = {tiles: '#59616b', box: '#e07b00', members: '#2b5797'};
    var KIND_ORDER = {tiles: 0, box: 1, members: 2};

    function isVisible(trace) {
        return trace.visible !== false && trace.visible !== 'legendonly';
    }

    // Which galaxy set a trace is, or null. Catalog traces (meta.kind) are not galaxies here.
    function traceKind(trace) {
        var name = String((trace && trace.name) || '');
        var meta = trace && trace.meta;
        if (!meta || !Array.isArray(meta.phz_median) || meta.kind) return null;
        if (name.indexOf('Members (ID') === 0) return 'members';
        if (name.indexOf('CATRED') === 0) return name.indexOf('Boxed') !== -1 ? 'box' : 'tiles';
        return null;
    }

    function bounds(range) {
        if (!Array.isArray(range) || range.length !== 2) return null;
        var a = Number(range[0]), b = Number(range[1]);
        if (!isFinite(a) || !isFinite(b)) return null;
        return [Math.min(a, b), Math.max(a, b)];
    }

    // The set's colour on the map (open markers: the outline colour)
    function markerColor(trace, fallback) {
        // "ZP vs. RS" members: the set's own colour, also while the hover highlight greys it
        if (trace.meta && trace.meta.member_set) return trace.meta.color;
        var m = trace.marker || {};
        var c = (m.line && typeof m.line.color === 'string') ? m.line.color : m.color;
        return typeof c === 'string' && c.indexOf('rgba(100, 100, 100, 0)') !== 0 ? c : fallback;
    }

    function collectSeries(data, xRange, yRange) {
        var xb = bounds(xRange), yb = bounds(yRange);
        var byLabel = {};
        var out = [];
        (data || []).forEach(function (trace) {
            if (!trace || !isVisible(trace)) return;
            var kind = traceKind(trace);
            if (!kind) return;
            var label = kind === 'tiles' ? 'CATRED MER tiles'
                : kind === 'box' ? 'CATRED box'
                : String(trace.name).replace(/\s*\(\d+ points.*$/, '');
            var s = byLabel[label];
            if (!s) {
                s = {label: label, kind: kind, color: markerColor(trace, KIND_COLORS[kind]), values: []};
                byLabel[label] = s;
                out.push(s);
            }
            var xs = trace.x || [], ys = trace.y || [], zs = trace.meta.phz_median;
            var n = Math.min(xs.length, ys.length, zs.length);
            for (var i = 0; i < n; i++) {
                var z = zs[i];
                if (z === null || z === undefined) continue;
                z = Number(z);
                if (!isFinite(z)) continue;
                var x = Number(xs[i]), y = Number(ys[i]);
                if (xb && !(x >= xb[0] && x <= xb[1])) continue;
                if (yb && !(y >= yb[0] && y <= yb[1])) continue;
                s.values.push(z);
            }
        });
        out.sort(function (a, b) { return KIND_ORDER[a.kind] - KIND_ORDER[b.kind]; });
        return out.filter(function (s) { return s.values.length > 0; });
    }

    function clusterZ(record) {
        if (!record || typeof record !== 'object') return null;
        var raw = record.Z_CLUSTER;
        if (raw === null || raw === undefined || raw === '') return null;
        var z = Number(raw);
        return isFinite(z) ? z : null;
    }

    function baseLayout() {
        return {
            template: 'plotly_white',
            font: {family: 'system-ui, -apple-system, Segoe UI, Roboto, sans-serif', size: 12, color: INK},
            paper_bgcolor: '#ffffff',
            plot_bgcolor: '#ffffff',
            margin: {l: 52, r: 16, t: 64, b: 84},
        };
    }

    function emptyFigure(message) {
        var layout = baseLayout();
        layout.xaxis = {visible: false};
        layout.yaxis = {visible: false};
        layout.annotations = [{
            text: message, xref: 'paper', yref: 'paper', x: 0.5, y: 0.5,
            xanchor: 'center', yanchor: 'middle', showarrow: false,
            font: {size: 12, color: MUTED},
        }];
        return {data: [], layout: layout};
    }

    function buildFigure(series, record, nbins, logY, viewLabel) {
        series = series || [];
        if (!series.length) {
            return emptyFigure('No CATRED galaxies or members in view.<br>' +
                '<span style="font-size:11px">Render CATRED (zoom in) or show a cluster\'s members.</span>');
        }
        var zc = clusterZ(record);
        var lo = Infinity, hi = -Infinity, total = 0;
        series.forEach(function (s) {
            total += s.values.length;
            s.values.forEach(function (v) { if (v < lo) lo = v; if (v > hi) hi = v; });
        });
        if (zc !== null) { lo = Math.min(lo, zc); hi = Math.max(hi, zc); }
        nbins = Math.max(1, Math.round(Number(nbins) || 40));
        if (!(hi > lo)) { lo -= 0.05; hi += 0.05; }
        var size = (hi - lo) / nbins;
        // Shared bins: every set is counted on the same edges; the last edge takes the max
        var xbins = {start: lo, end: hi + size * 1e-6, size: size};

        var data = series.map(function (s) {
            return {
                type: 'histogram', x: s.values, xbins: xbins,
                name: s.label + ' (' + s.values.length + ')',
                marker: {color: s.color, line: {color: s.color, width: 0.5}},
                opacity: 0.55,
                hovertemplate: 'z %{x}<br>%{y} galaxies<extra>' + s.label + '</extra>',
            };
        });

        var layout = baseLayout();
        layout.barmode = 'overlay';
        layout.bargap = 0.02;
        layout.showlegend = true;
        layout.legend = {orientation: 'h', yanchor: 'top', y: -0.2, xanchor: 'left', x: 0, font: {size: 11}};
        layout.title = {
            text: 'PHZ_MEDIAN in view — ' + total + ' galaxies' +
                (viewLabel ? '<br><span style="font-size:11px;color:' + MUTED + '">' + viewLabel + '</span>' : ''),
            x: 0, xanchor: 'left', y: 0.98, yanchor: 'top', font: {size: 13},
        };
        layout.xaxis = {title: {text: 'Photometric redshift (PHZ_MEDIAN)'}, gridcolor: GRID, zeroline: false};
        layout.yaxis = {title: {text: 'Galaxies'}, gridcolor: GRID, zeroline: false,
                        type: logY ? 'log' : 'linear'};
        layout.shapes = [];
        layout.annotations = [];
        if (zc !== null) {
            var id = record.ID_UNIQUE_CLUSTER;
            layout.shapes.push({
                type: 'line', xref: 'x', yref: 'paper', x0: zc, x1: zc, y0: 0, y1: 1,
                line: {color: Z_LINE_COLOR, width: 2, dash: 'dash'}, layer: 'above',
            });
            layout.annotations.push({
                text: 'Z_CLUSTER = ' + zc.toFixed(3) +
                    (id !== null && id !== undefined && id !== '' ? ' (ID ' + id + ')' : ''),
                xref: 'x', yref: 'paper', x: zc, y: 1, xanchor: 'left', yanchor: 'bottom',
                showarrow: false, font: {size: 11, color: Z_LINE_COLOR},
                bgcolor: 'rgba(255,255,255,0.8)',
            });
        }
        return {data: data, layout: layout};
    }

    function viewLabel(xb, yb) {
        if (!xb || !yb) return '';
        return 'RA ' + xb[0].toFixed(3) + '–' + xb[1].toFixed(3) + '°, Dec ' +
            yb[0].toFixed(3) + '–' + yb[1].toFixed(3) + '°';
    }

    var api = {collectSeries: collectSeries, buildFigure: buildFigure, traceKind: traceKind,
               clusterZ: clusterZ};

    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    if (typeof window === 'undefined' || typeof document === 'undefined') return;

    function plotDiv() {
        var host = document.getElementById('cluster-plot');
        if (!host) return null;
        return host.classList.contains('js-plotly-plot') ? host : host.querySelector('.js-plotly-plot');
    }

    // Wait a frame so Plotly has applied the latest figure / relayout, then draw from the
    // live map: its traces (with legend visibility) and its axis ranges.
    function refresh(record, nbins, logY) {
        var raf = window.requestAnimationFrame || function (f) { return setTimeout(f, 16); };
        raf(function () {
            var gd = plotDiv();
            var fl = gd && gd._fullLayout;
            var xr = fl && fl.xaxis && fl.xaxis.range;
            var yr = fl && fl.yaxis && fl.yaxis.range;
            var series = collectSeries(gd ? gd.data : [], xr, yr);
            var fig = buildFigure(series, record, nbins, logY, viewLabel(bounds(xr), bounds(yr)));
            if (window.dash_clientside && window.dash_clientside.set_props) {
                window.dash_clientside.set_props('phz-galaxy-z-plot', {figure: fig});
            }
        });
    }

    api.refresh = refresh;
    window.cvGalaxyZ = api;
})();
