/*
 * Plotly marker styles for the Aladin view, injected into the page by
 * src/cluster_dash_app.py. The figure's own traces are the only source of marker style:
 * the overlay callback (callbacks/ui_callbacks.py) reads each point's style here and the
 * Aladin bridge draws it, so a colour, size or shape changed on the map needs no second
 * definition.
 *
 * - window.cvMarkerStyle.arr(v): a Plotly array, decoded if sent as typed binary.
 * - window.cvMarkerStyle.styler(marker): function(i) giving the style of point i:
 *   {symbol, size, fill, stroke, width, opacity}. styleAt(marker, i) does one point.
 * - window.cvMarkerStyle.draw(style, under): canvas with the marker, over the markers
 *   listed in `under` (halo, white outline).
 */
(function () {
    'use strict';

    var TYPED = {f8: Float64Array, f4: Float32Array, i4: Int32Array, u4: Uint32Array,
                 i2: Int16Array, u2: Uint16Array, i1: Int8Array, u1: Uint8Array,
                 u1c: Uint8ClampedArray};

    // Plotly 6 sends numpy arrays as typed binary ({dtype, bdata, shape}); the figure held
    // by Dash keeps that form, so decode before indexing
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

    // function(i) for a marker property that is one value or one value per point
    function perPoint(v, fallback) {
        if (v == null) return function () { return fallback; };
        if (typeof v !== 'object') return function () { return v; };
        var values = arr(v);
        return function (i) { return values[i] != null ? values[i] : fallback; };
    }

    // Colours may be numbers into a colorscale: TraceCreator._line_colors sends a palette
    // with one stop per colour, so the nearest stop is the colour
    function colors(spec, fallback) {
        spec = spec || {};
        var at = perPoint(spec.color, fallback);
        var scale = spec.colorscale;
        if (!Array.isArray(scale) || !scale.length) return at;
        var lo = spec.cmin != null ? spec.cmin : 0;
        var span = (spec.cmax != null ? spec.cmax : 1) - lo;
        return function (i) {
            var c = at(i);
            if (typeof c !== 'number') return c;
            var f = span ? (c - lo) / span : 0;
            var best = scale[0];
            scale.forEach(function (stop) {
                if (Math.abs(stop[0] - f) < Math.abs(best[0] - f)) best = stop;
            });
            return best[1];
        };
    }

    function styler(marker) {
        marker = marker || {};
        var line = marker.line || {};
        var symbolAt = perPoint(marker.symbol, 'circle');
        var sizeAt = perPoint(marker.size, 6);
        var fillAt = colors(marker, 'gray');
        var lineAt = colors(line, '#444');
        var widthAt = perPoint(line.width, null);
        var opacityAt = perPoint(marker.opacity, 1);
        return function (i) {
            var symbol = String(symbolAt(i));
            var open = /-open$/.test(symbol), thin = /-thin$/.test(symbol);
            var width = widthAt(i);
            return {
                symbol: symbol,
                // Half pixels, so sizes that vary per source (Kron radius) share canvases
                size: Math.round(sizeAt(i) * 2) / 2,
                // As Plotly: open symbols are outlines in marker.color (line.color is
                // ignored), thin ones are lines in line.color
                fill: (open || thin) ? null : fillAt(i),
                stroke: open ? fillAt(i) : lineAt(i),
                width: width != null ? width : ((open || thin) ? 1 : 0),
                opacity: opacityAt(i)
            };
        };
    }

    function styleAt(marker, i) { return styler(marker)(i); }

    // Outline of a symbol around (m, m), in Plotly's proportions (r: half the marker size)
    function trace(ctx, symbol, r, m) {
        function path(pts, close) {
            pts.forEach(function (p, i) {
                if (i) ctx.lineTo(m + p[0], m + p[1]); else ctx.moveTo(m + p[0], m + p[1]);
            });
            if (close) ctx.closePath();
        }
        function poly(pts) { path(pts, true); }
        function ring(outer, inner, n) {  // star (inner < outer) or regular polygon
            var pts = [];
            for (var i = 0; i < 2 * n; i++) {
                var a = -Math.PI / 2 + i * Math.PI / n, rr = (i % 2) ? inner : outer;
                pts.push([rr * Math.cos(a), rr * Math.sin(a)]);
            }
            return pts;
        }
        function circle() { ctx.moveTo(m + r, m); ctx.arc(m, m, r, 0, 2 * Math.PI); }
        function plusLines(d) { path([[0, d], [0, -d]]); path([[d, 0], [-d, 0]]); }
        function crossLines(d) { path([[d, d], [-d, -d]]); path([[d, -d], [-d, d]]); }

        var t = r * 2 / Math.sqrt(3), c = r * 0.4, p = r * 1.2, d = r * 1.3;
        var plus = [[p, c], [c, c], [c, p], [-c, p], [-c, c], [-p, c],
                    [-p, -c], [-c, -c], [-c, -p], [c, -p], [c, -c], [p, -c]];
        switch (symbol) {
        case 'square': poly([[-r, -r], [r, -r], [r, r], [-r, r]]); break;
        case 'diamond': poly([[0, -d], [d, 0], [0, d], [-d, 0]]); break;
        case 'diamond-wide':
            poly([[0, -0.7 * r], [1.4 * r, 0], [0, 0.7 * r], [-1.4 * r, 0]]); break;
        case 'diamond-tall':
            poly([[0, -1.4 * r], [0.7 * r, 0], [0, 1.4 * r], [-0.7 * r, 0]]); break;
        case 'triangle-up': poly([[-t, r / 2], [t, r / 2], [0, -r]]); break;
        case 'triangle-down': poly([[-t, -r / 2], [t, -r / 2], [0, r]]); break;
        case 'star': poly(ring(1.4 * r, 1.4 * 0.382 * r, 5)); break;
        case 'hexagon': poly(ring(r, r, 3)); break;
        case 'cross': poly(plus); break;
        case 'x':
            poly(plus.map(function (q) {
                return [(q[0] - q[1]) / Math.SQRT2, (q[0] + q[1]) / Math.SQRT2];
            }));
            break;
        case 'cross-thin': plusLines(1.4 * r); break;
        case 'x-thin': crossLines(r); break;
        case 'circle-cross': plusLines(r); circle(); break;
        case 'circle-x': crossLines(r / Math.SQRT2); circle(); break;
        default: circle();
        }
    }

    function draw(style, under) {
        var all = (under || []).concat([style]);
        var half = 0;
        all.forEach(function (s) { half = Math.max(half, s.size * 0.7 + s.width / 2 + 1); });
        var m = Math.ceil(half);
        var canvas = document.createElement('canvas');
        canvas.width = canvas.height = 2 * m;
        var ctx = canvas.getContext('2d');
        all.forEach(function (s) {
            ctx.globalAlpha = s.opacity;
            ctx.beginPath();
            trace(ctx, s.symbol.replace(/-open$/, ''), s.size / 2, m);
            if (s.fill) { ctx.fillStyle = s.fill; ctx.fill(); }
            if (s.width > 0) { ctx.lineWidth = s.width; ctx.strokeStyle = s.stroke; ctx.stroke(); }
        });
        return canvas;
    }

    var api = {arr: arr, styler: styler, styleAt: styleAt, draw: draw};
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    if (typeof window !== 'undefined') window.cvMarkerStyle = api;
})();
