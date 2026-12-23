"""Aladin markers carry the size, colour and shape of the standard view.

The clientside functions are taken from callbacks/ui_callbacks.py and ui/marker_style.js and
run in node on traces built by the real Python trace code, serialised as the browser gets
them (Plotly typed arrays included).
"""

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

import numpy as np
import plotly.graph_objects as go

from cluster_visualization.src.visualization import catalog_traces
from cluster_visualization.src.visualization.catred_proximity import create_glow_trace
from cluster_visualization.src.visualization.traces import TraceCreator

PKG = Path(__file__).resolve().parents[1]
STYLE_JS = PKG / "ui" / "marker_style.js"
UI_CALLBACKS = PKG / "callbacks" / "ui_callbacks.py"

RA = [54.10, 54.12, 54.14]
DEC = [-50.00, -50.01, -50.02]


def _clientside(signature):
    """A clientside function of callbacks/ui_callbacks.py, found by its signature."""
    match = re.search(
        r'"""\s*(' + re.escape(signature) + r'.*?)"""', UI_CALLBACKS.read_text(), re.S
    )
    assert match, f"clientside callback not found: {signature}"
    return match.group(1)


HARNESS = r"""
const fs = require('fs');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
function canvas() {
    const calls = [];
    const ctx = new Proxy({calls}, {
        get(t, k) { return k in t ? t[k] : (...a) => { calls.push([String(k), ...a]); }; },
        set(t, k, v) { t[k] = v; calls.push(['=' + String(k), v]); return true; },
    });
    return {width: 0, height: 0, calls, getContext() { return ctx; }};
}
const els = {'aladin-div': {offsetWidth: 800, offsetHeight: 600}};
global.document = {createElement: canvas, getElementById: id => els[id] || null,
                   querySelector: () => null};
global.fetch = () => {};
const triggeredBy = (...ids) => {
    window.dash_clientside.callback_context = {triggered: ids.map(i => ({prop_id: i}))};
};
global.window = {dash_clientside: {no_update: 'NU'}};
window.cvMarkerStyle = require(input.stylePath);
const S = window.cvMarkerStyle;
const gate = eval('(' + input.overlay + ')');
const bridge = eval('(' + input.bridge + ')');
const figure = data => ({layout: {xaxis: {range: [54.2, 54.0]}, yaxis: {range: [-50.1, -49.9]}}, data});
const build = (data, mode) => gate(null, mode || 'aladin', figure(data), null, null, {aladin_enter_fov: 0.25});
(async () => { console.log(JSON.stringify(await (async () => { %s })())); })()
    .then(() => process.exit(0))
    .catch(e => { console.error(e); process.exit(1); });
"""


def run_js(body, **data):
    payload = dict(
        data,
        stylePath=str(STYLE_JS),
        overlay=_clientside(
            "function(relayoutData, viewMode, figure, survey, maskHipsPath, settings)"
        ),
        bridge=_clientside("function(overlayData, viewMode)"),
    )
    out = subprocess.run(
        ["node", "-e", HARNESS.replace("%s", body)],
        input=json.dumps(payload), capture_output=True, text=True, timeout=60,
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def as_sent(*traces):
    """Traces as the browser receives them."""
    return json.loads(go.Figure(data=list(traces)).to_json())["data"]


def cluster_trace(name, symbol, colors, **kwargs):
    """A merged-cluster trace as TraceCreator builds it: markers carry only the ID."""
    return go.Scattergl(
        x=np.float32(RA), y=np.float32(DEC), mode="markers", name=name,
        customdata=np.float32([1, 2, 3]),
        marker=dict(size=10, symbol=symbol, line=TraceCreator._line_colors(colors)), **kwargs,
    )


def with_outlines(*traces):
    return TraceCreator._with_outlines(list(traces), {})


@unittest.skipUnless(shutil.which("node"), "node not installed")
class MarkerStyleTest(unittest.TestCase):
    def style(self, marker, *indices):
        trace = as_sent(go.Scattergl(x=RA, y=DEC, marker=marker))[0]
        return run_js("return input.i.map(i => S.styleAt(input.marker, i));",
                      marker=trace["marker"], i=list(indices))

    def test_palette_colours_per_point(self):
        line = TraceCreator._line_colors(["red", "blue", "green"])
        got = self.style(dict(size=10, symbol="x-thin", line=line), 0, 1, 2)
        self.assertEqual([s["stroke"] for s in got], ["red", "blue", "green"])
        self.assertEqual({(s["symbol"], s["size"], s["width"]) for s in got}, {("x-thin", 10, 2)})
        self.assertEqual({s["fill"] for s in got}, {None})

    def test_sizes_per_point(self):
        got = self.style(dict(size=np.array([4.0, 8.1, 12.0]), symbol="circle",
                              color="rgba(100, 100, 100, 0)", line=dict(width=2, color="black")),
                         0, 1, 2)
        self.assertEqual([s["size"] for s in got], [4, 8, 12])  # rounded to half pixels
        self.assertEqual(got[0]["stroke"], "black")
        self.assertEqual(got[0]["fill"], "rgba(100, 100, 100, 0)")

    def test_open_symbols_take_marker_color_like_plotly(self):
        got = self.style(dict(size=9, symbol="square-open", color="#ff8800",
                              line=dict(width=1.5, color="black")), 0)[0]
        self.assertEqual((got["stroke"], got["fill"], got["width"]), ("#ff8800", None, 1.5))

    def test_every_symbol_draws_its_own_shape(self):
        symbols = list(catalog_traces.SYMBOLS) + [
            "x-thin", "cross-thin", "circle-x-open", "circle-cross-open", "diamond-wide-open",
            "diamond-tall-open",
        ]
        drawn = run_js(
            """return input.symbols.map(symbol => {
                const c = S.draw(S.styleAt({symbol, size: 10, color: 'red', line: {color: 'blue', width: 1}}, 0));
                return {width: c.width, calls: c.calls};
            });""", symbols=symbols)
        shapes = [json.dumps(d["calls"]) for d in drawn]
        self.assertEqual(len(set(shapes)), len(symbols))
        self.assertTrue(all(d["width"] >= 10 for d in drawn))

    def test_thin_symbols_have_plotly_arm_lengths(self):
        plus, cross = run_js(
            """return ['cross-thin', 'x-thin'].map(symbol => {
                const c = S.draw({symbol, size: 10, fill: null, stroke: 'red', width: 2, opacity: 1}, []);
                return c.calls.filter(a => a[0] === 'moveTo' || a[0] === 'lineTo')
                              .map(a => [a[1] - c.width / 2, a[2] - c.width / 2]);
            });""")
        self.assertEqual(max(abs(v) for p in plus for v in p), 7)
        self.assertTrue(all(0 in [abs(v) for v in p] for p in plus))
        self.assertEqual({abs(v) for p in cross for v in p}, {5})


@unittest.skipUnless(shutil.which("node"), "node not installed")
class OverlayLayersTest(unittest.TestCase):
    def layers(self, *traces):
        overlay = run_js("return build(input.traces)[2];", traces=as_sent(*traces))
        return overlay["layers"]

    def test_amico_with_id_only_markers_stays_amico(self):
        layers = self.layers(*with_outlines(
            cluster_trace("Merged PZWAV", "x-thin", ["royalblue"] * 3, legendgroup="p"),
            cluster_trace("Merged AMICO", "cross-thin", ["tomato", "red", "tomato"], legendgroup="a"),
        ))
        self.assertEqual([la["name"] for la in layers], ["PZWAV Clusters", "AMICO Clusters"])
        amico = layers[1]
        strokes = [amico["styles"][p["s"]]["style"]["stroke"] for p in amico["pts"]]
        self.assertEqual(strokes, ["tomato", "red", "tomato"])
        self.assertEqual(len(amico["styles"]), 2)
        self.assertEqual(amico["styles"][0]["style"]["symbol"], "cross-thin")
        self.assertEqual(amico["pts"][0]["name"], "ID 1")

    def test_halo_and_outline_are_drawn_under_the_marker(self):
        halo = create_glow_trace(RA, DEC, size=28, shape="circle", name="Merged PZWAV (in CATRED region)")
        halo.legendgroup = "p"
        layers = self.layers(*with_outlines(
            cluster_trace("PZWAV (Merged)", "x-thin", ["royalblue"] * 3, legendgroup="p"),
            halo,
            cluster_trace("PZWAV (Merged, near CATRED) - 3 clusters", "x-thin", ["royalblue"] * 3,
                          legendgroup="p"),
        ))
        self.assertEqual(len(layers), 1)
        self.assertEqual(len(layers[0]["pts"]), 6)
        away, near = layers[0]["styles"]
        self.assertEqual([u["stroke"] for u in away["under"]], [TraceCreator.OUTLINE_COLOR])
        self.assertEqual([(u["size"], u["opacity"]) for u in near["under"]], [(28, 0.3), (10, 1)])

    def test_catred_members_catalog_and_selection(self):
        spec_marker = catalog_traces.marker_style("star", 13, "#ff8800")
        layers = self.layers(
            go.Scatter(x=[54.1], y=[-50.0], mode="markers", name="__selected_cluster__",
                       marker=dict(symbol="square-open", size=18, color="yellow",
                                   line=dict(color="yellow", width=2))),
            go.Scattergl(x=RA, y=DEC, mode="markers", name="CATRED Masked - Boxed",
                         marker=dict(size=[4, 6, 6], symbol="circle", color="rgba(100, 100, 100, 0)",
                                     line=dict(width=2, color="lime"))),
            go.Scattergl(x=RA, y=DEC, mode="markers", name="Members (ID 4)",
                         marker=dict(symbol="diamond-wide-open", size=15, color="magenta",
                                     line=dict(width=1.5, color="magenta"))),
            go.Scattergl(x=RA, y=DEC, mode="markers", name="Catalog: PZWAV spec",
                         marker=dict(spec_marker, opacity=0.6),
                         meta=dict(kind="catalog", catalog_id="x", label="My spec", color="#ff8800")),
        )
        self.assertEqual([la["name"] for la in layers],
                         ["CATRED", "Members", "My spec", "Selected cluster"])
        catred, members, galaxies, selected = [la["styles"][0]["style"] for la in layers]
        self.assertEqual((catred["size"], catred["stroke"]), (4, "lime"))
        self.assertEqual([p["s"] for p in layers[0]["pts"]], [0, 1, 1])
        self.assertEqual((members["symbol"], members["size"], members["stroke"]),
                         ("diamond-wide-open", 15, "magenta"))
        self.assertEqual((galaxies["symbol"], galaxies["size"], galaxies["fill"],
                          galaxies["stroke"], galaxies["opacity"]),
                         ("star", 13, "#ff8800", "black", 0.6))
        self.assertEqual((selected["symbol"], selected["size"], selected["stroke"]),
                         ("square-open", 18, "yellow"))

    def test_zp_and_rs_members_are_two_layers_in_their_own_colours(self):
        def member_set(label, symbol, drawn, own):
            return go.Scattergl(
                x=RA, y=DEC, mode="markers", name=f"Members (ID 4) {label}",
                marker=dict(symbol=symbol, size=10, color=drawn, line=dict(width=1.5, color=drawn)),
                meta=dict(member_set=label.lower(), color=own))

        layers = self.layers(  # RS greyed by the hover highlight
            member_set("ZP", "diamond-wide-open", "#FF8C00", "#FF8C00"),
            member_set("RS", "diamond-tall-open", "#c4c8cc", "#00BFFF"))
        self.assertEqual([(la["name"], la["color"]) for la in layers],
                         [("Members ZP", "#FF8C00"), ("Members RS", "#00BFFF")])
        self.assertEqual([la["styles"][0]["style"]["stroke"] for la in layers], ["#FF8C00", "#00BFFF"])

    def test_hidden_and_marker_less_traces_are_left_out(self):
        hidden = cluster_trace("Merged PZWAV", "x-thin", ["red"] * 3, visible="legendonly")
        self.assertEqual(self.layers(
            *with_outlines(hidden),
            go.Scatter(x=RA, y=DEC, mode="lines", name="Merged pair PZWAV"),
            go.Heatmap(x=RA, y=DEC, z=np.ones((3, 3)), name="Merged clusters (density)"),
        ), [])

    def test_figure_change_is_ignored_outside_aladin(self):
        got = run_js(
            """triggeredBy('cluster-plot.figure');
               const only = build(input.traces, 'plotly'), live = build(input.traces, 'aladin');
               triggeredBy('cluster-plot.relayoutData', 'cluster-plot.figure');
               return [only, live[2].layers.length, build(input.traces, 'plotly')[0]];""",
            traces=as_sent(cluster_trace("Merged PZWAV", "x-thin", ["red"] * 3)))
        self.assertEqual(got, [["NU"] * 6, 1, False])


BRIDGE = r"""
const log = [];
let catalogs = [];
global.A = window.A = {
    source: (ra, dec, data) => ({ra, dec, data}),
    catalog: o => ({o, sources: [], addSources(s) { this.sources = s.map(x => ({...x, image: o.shape(x)})); }}),
};
window._aladinInstance = {
    gotoRaDec: () => log.push('goto'), setFov: () => {}, setImageSurvey: () => log.push('survey'),
    addCatalog: c => { catalogs.push(c); log.push('add ' + c.o.name); },
    removeLayer: c => { catalogs = catalogs.filter(x => x !== c); },
};
const wait = () => new Promise(r => setTimeout(r, 90));
const step = async (data, trigger) => {
    log.length = 0;
    triggeredBy(trigger);
    bridge(data, 'aladin');
    await wait();
    return log.slice();
};
const a = build(input.before)[2], b = build(input.after)[2];
const first = await step(a, 'view-mode-store.data');
const same = await step(JSON.parse(JSON.stringify(a)), 'aladin-overlay-data-store.data');
els['aladin-div'].offsetWidth = 500;  // a resized panel must not recentre the view either
const restyled = await step(b, 'aladin-overlay-data-store.data');
const strokes = catalogs[0].sources.map(s => s.image.calls.filter(c => c[0] === '=strokeStyle').pop()[1]);
const n = catalogs.length;
const moved = JSON.parse(JSON.stringify(b)); moved.viewport.ra += 0.1;
return {first, same, restyled, strokes, n,
        moved: await step(moved, 'aladin-overlay-data-store.data'),
        reentry: await step(moved, 'view-mode-store.data')};
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class BridgeTest(unittest.TestCase):
    def test_style_change_redraws_without_moving_the_view(self):
        got = run_js(
            BRIDGE,
            before=as_sent(cluster_trace("Merged AMICO", "cross-thin", ["tomato"] * 3)),
            after=as_sent(cluster_trace("Merged AMICO", "cross-thin", ["lime", "red", "lime"])),
        )
        full = ["goto", "survey", "add AMICO Clusters"]
        self.assertEqual(got["first"], full)
        self.assertEqual(got["same"], [])
        self.assertEqual(got["restyled"], ["add AMICO Clusters"])
        self.assertEqual(got["strokes"], ["lime", "red", "lime"])
        self.assertEqual(got["n"], 1)  # the old layer is gone
        self.assertEqual(got["moved"], full)
        self.assertEqual(got["reentry"], full)


MEMBER_HOVER = r"""
window.cvMemberCompare = require(input.comparePath);
let cats = [], redraws = 0, moves = 0;
const events = {}, leave = [];
global.A = window.A = {
    source: (ra, dec, data) => ({ra, dec, data, setImage(c) { this.image = c; }}),
    catalog: o => ({o, reportChange() { redraws++; },
                    addSources(s) { this.sources = s; s.forEach(x => x.setImage(o.shape(x))); }}),
    aladin: () => ({on(e, f) { events[e] = f; }, gotoRaDec() { moves++; }, setFov() {}, setImageSurvey() {},
                    addCatalog: c => { cats.push(c); }, removeLayer: c => { cats = cats.filter(x => x !== c); }}),
};
els['aladin-div'].addEventListener = (e, f) => { if (e === 'mouseleave') leave.push(f); };
const wait = ms => new Promise(r => setTimeout(r, ms));
const colors = () => cats.map(c => [...new Set(c.sources.map(
    s => s.image.calls.filter(x => x[0] === '=strokeStyle').pop()[1]))].join());
const draw = async (data, trigger) => { triggeredBy(trigger); bridge(build(data)[2], 'aladin'); await wait(90); };
await draw(input.traces, 'view-mode-store.data');
const at = (c, i) => cats[c].sources[i];
let last = null;
const hover = (c, i) => {  // Aladin reports the new source before it leaves the old one
    const next = c === null ? null : at(c, i);
    if (next) events.objectHovered(next);
    if (last) events.objectHoveredStop(last);
    last = next;
    return colors();
};
const out = {names: cats.map(c => c.o.name), start: colors()};
out.sharedFirst = hover(1, 0);
out.zp = hover(1, 1);
out.next = hover(1, 2); await wait(200); out.nextLater = colors();
out.shared = hover(2, 0); await wait(200); out.sharedLater = colors();
out.rs = hover(2, 1);
hover(null); await wait(200); out.empty = colors();
hover(1, 1); hover(0, 0); await wait(200); out.cluster = colors();
hover(1, 1); leave[0](); out.left = colors();
hover(2, 1); redraws = 0;
await draw(input.bigger, 'cluster-plot.figure'); out.redrawn = colors(); last = null;
out.after = hover(1, 1); out.redraws = redraws; out.moves = moves;
return out;
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class MemberHoverTest(unittest.TestCase):
    """"ZP vs. RS" members in Aladin: hovering a member greys the other set."""

    @staticmethod
    def traces(size):
        def member_set(label, color):
            return go.Scattergl(
                x=RA, y=DEC, mode="markers", name=f"Members (ID 4) {label}",
                marker=dict(symbol="diamond-wide-open", size=size, color=color,
                            line=dict(width=1.5, color=color)),
                meta=dict(member_set=label.lower(), color=color, shared=[True, False, False]))
        return as_sent(cluster_trace("Merged PZWAV", "x-thin", ["red"] * 3),
                       member_set("ZP", "#FF8C00"), member_set("RS", "#00BFFF"))

    def test_hover(self):
        got = run_js(MEMBER_HOVER, traces=self.traces(10), bigger=self.traces(14),
                     comparePath=str(PKG / "ui" / "member_compare.js"))
        grey = "#c4c8cc"
        own, zp, rs = (["red", "#FF8C00", "#00BFFF"], ["red", "#FF8C00", grey], ["red", grey, "#00BFFF"])
        self.assertEqual(got["names"], ["PZWAV Clusters", "Members ZP", "Members RS"])
        for key in ("start", "sharedFirst", "empty", "cluster", "left", "redrawn"):
            self.assertEqual(got[key], own, key)
        for key in ("zp", "next", "nextLater", "shared", "sharedLater", "after"):
            self.assertEqual(got[key], zp, key)
        self.assertEqual(got["rs"], rs)
        self.assertGreater(got["redraws"], 0)
        self.assertEqual(got["moves"], 0)


class OpenMarkerColourTest(unittest.TestCase):
    """Plotly draws "-open" symbols in marker.color and ignores line.color."""

    def test_outline_of_open_markers_is_white(self):
        marker = go.Scattergl(x=RA, y=DEC, mode="markers", name="PZWAV Unmerged-Tile 1",
                              marker=dict(symbol="circle-x-open", size=10, color="red"))
        outline = with_outlines(marker)[0]
        self.assertEqual(outline.marker.color, TraceCreator.OUTLINE_COLOR)

    def test_unmerged_markers_take_the_tile_colour(self):
        creator = TraceCreator()
        dtype = [(c, float) for c in ("RIGHT_ASCENSION_CLUSTER", "DECLINATION_CLUSTER",
                                      "SNR_CLUSTER", "Z_CLUSTER")]
        rows = np.array([(54.1, -50.0, 5.0, 0.5)], dtype=dtype)
        creator._find_unmerged_mask = lambda *args: np.array([True])
        traces = []
        creator._add_unmerged_cluster_traces(
            traces,
            {"algorithm": "PZWAV", "data_detcluster_by_cltile": {
                "1": {"detfits_data": rows, "tile_id": "1", "algorithm": "PZWAV"}}},
            rows, None, None, None, None, None, None,
        )
        self.assertEqual(traces[0].marker.color, creator.colors_list[1])


if __name__ == "__main__":
    unittest.main()
