"""Cluster members, "ZP vs. RS": both PMEM branches drawn at one threshold."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import plotly.graph_objects as go

from cluster_visualization.callbacks.cluster_modal_callbacks import ClusterModalCallbacks

PKG = Path(__file__).resolve().parents[1]
NAN = float("nan")

# galaxy:      0 both  1 ZP    2 RS    3 none  4 no PMEM  5 both, faint, far out
PMEM_ZP = [0.9, 0.8, 0.1, 0.2, NAN, 0.7]
PMEM_RS = [0.9, NAN, 0.8, 0.5, NAN, 0.7]


def columns():
    n = len(PMEM_ZP)
    return {
        "ra": [10.0, 10.0, 10.0, 10.0, 10.0, 10.1], "dec": [0.0] * n,
        "phz_pdf": [[float(i)] for i in range(n)], "phz_mode_1": [0.5] * n,
        "phz_median": [0.1 * i for i in range(n)], "phz_70_int": [[0, 1]] * n,
        "pmem_zp": PMEM_ZP, "pmem_rs": PMEM_RS,
        "flux_h_unif": [100.0] * (n - 1) + [0.001],
    }


class _App:
    """Records server callbacks by function name."""

    def __init__(self):
        self.fns = {}

    def callback(self, *args, **kwargs):
        def keep(fn):
            self.fns[fn.__name__] = fn
            return fn
        return keep

    def clientside_callback(self, *args, **kwargs):
        pass


def make(empty=False):
    cols = columns()
    rows = np.array([(7, i) for i in range(6)], dtype=[("ID_UNIQUE_CLUSTER", int), ("OBJECT_ID", int)])
    cb = ClusterModalCallbacks.__new__(ClusterModalCallbacks)
    cb.app = _App()
    cb.members_full = {}
    cb.selected_cluster = {"merged_cluster_id": 7, "ra": 10.0, "dec": 0.0,
                           "merged_record": {"RADIUS_ZP": 1.0, "RADIUS_RS": 2.0}}
    cb.catred_handler = SimpleNamespace(current_catred_data=None)
    cb.richcl_maglim_handler = SimpleNamespace(available=True, get_maglim=lambda z: 24.0)
    cb.data_loader = SimpleNamespace(
        load_data=lambda select_algorithm: {}, get_gluematchcat_members=lambda data: rows,
        members_for_cluster=lambda members, cid: members)
    order = ("ra", "dec", "phz_pdf", "phz_mode_1", "phz_median", "phz_70_int",
             "pmem_zp", "pmem_rs", "flux_h_unif")
    cb._fetch_member_radec = lambda ids, data, matched=None: tuple(
        np.array(cols[k]) if k in ("ra", "dec") else cols[k] for k in order)
    cb._setup_cluster_members_callback()
    return cb


def members(fig):
    return [t for t in fig["data"] if t["name"].startswith("Members")]


def text(component):
    if component is None or isinstance(component, (str, int, float)):
        return str(component or "")
    if isinstance(component, (list, tuple)):
        return "".join(text(c) for c in component)
    return text(getattr(component, "children", None))


class KeepTest(unittest.TestCase):
    def keep(self, branch, threshold=0.5, mag=False, radius="none"):
        return make()._members_keep(columns(), branch, threshold, mag, radius).tolist()

    def test_branches_at_one_threshold(self):
        self.assertEqual(self.keep("zp"), [0, 1, 5])
        self.assertEqual(self.keep("rs"), [0, 2, 5])  # strictly above, no NaN
        self.assertEqual(self.keep(None), [0, 1, 2, 3, 4, 5])
        self.assertEqual(self.keep("rs", 0.95), [])

    def test_magnitude_and_radius_cut_both_branches(self):
        for kwargs in ({"mag": True}, {"radius": "zp"}, {"radius": "rs"}):
            self.assertEqual(self.keep("zp", **kwargs), [0, 1])
            self.assertEqual(self.keep("rs", **kwargs), [0, 2])


class CallbackTest(unittest.TestCase):
    def setUp(self):
        self.cb = make()
        self.start = go.Figure(go.Scatter(x=[1], y=[1], name="Merged PZWAV")).to_dict()

    def show(self, mode, fig=None, threshold=0.5):
        return self.cb.app.fns["show_tab_cluster_members"](
            1, "BOTH", fig or self.start, "#123456", 12, mode, threshold, False, "none")

    def apply(self, mode, fig, threshold=0.5):
        return self.cb.app.fns["apply_members_filter"](
            1, fig, mode, threshold, False, "none", "#123456", 12)

    def test_two_sets_in_branch_colours(self):
        alert, fig = self.show("compare")[:2]
        zp, rs = members(fig)
        self.assertEqual([zp["name"], rs["name"]], ["Members (ID 7) ZP", "Members (ID 7) RS"])
        self.assertEqual([t["marker"]["symbol"] for t in (zp, rs)],
                         ["diamond-wide-open", "diamond-tall-open"])
        self.assertEqual([t["marker"]["color"] for t in (zp, rs)], ["#FF8C00", "#00BFFF"])
        self.assertEqual([t["marker"]["size"] for t in (zp, rs)], [12, 12])
        self.assertEqual(zp["meta"]["shared"], [True, False, True])
        self.assertEqual(len(zp["meta"]["phz_median"]), 3)
        self.assertNotIn("kind", zp["meta"])
        for part in ("ZP: 3", "RS: 3", "In both: 2", "ZP only: 1", "RS only: 1"):
            self.assertIn(part, text(alert))

    def test_switching_modes_leaves_no_stale_traces(self):
        fig = self.show("compare")[1]
        fig = self.apply("zp", fig)[0]
        (only,) = members(fig)
        self.assertEqual((only["name"], only["marker"]["color"], only["marker"]["size"]),
                         ("Members (ID 7)", "#123456", 12))
        self.assertEqual(set(only["meta"]), {"phz_median"})
        fig = self.apply("compare", fig)[0]
        self.assertEqual(len(members(fig)), 2)
        fig = self.apply("none", fig)[0]
        self.assertEqual([len(t["x"]) for t in members(fig)], [6])
        self.assertEqual(len(fig["data"]), 2)

    def test_single_mode_keeps_the_plotted_colour(self):
        fig = self.show("none")[1]
        members(fig)[0]["marker"]["color"] = "#abcdef"
        self.assertEqual(members(self.apply("rs", fig)[0])[0]["marker"]["color"], "#abcdef")

    def test_empty_sets(self):
        fig = self.show("compare")[1]
        fig, alert = self.apply("compare", fig, threshold=0.85)
        self.assertEqual([len(t["x"]) for t in members(fig)], [1, 1])
        fig, alert = self.apply("compare", fig, threshold=0.95)
        self.assertEqual(members(fig), [])
        self.assertIn("ZP: 0", text(alert))

    def test_click_data_holds_the_rows_drawn(self):
        fig = self.show("rs")[1]
        clicks = self.cb.catred_handler.current_catred_data
        self.assertEqual(clicks["Members (ID 7)"]["phz_pdf"], [[0.0], [2.0], [5.0]])
        self.apply("compare", fig)
        self.assertEqual(sorted(clicks), ["Members (ID 7) RS", "Members (ID 7) ZP"])
        self.assertEqual(clicks["Members (ID 7) ZP"]["phz_pdf"], [[0.0], [1.0], [5.0]])

    def test_filters_work_after_the_click_data_is_reset(self):
        fig = self.show("compare")[1]
        self.cb.catred_handler.current_catred_data = None  # e.g. CATRED cleared
        self.assertEqual(len(members(self.apply("zp", fig)[0])[0]["x"]), 3)


HARNESS = r"""
const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));
global.window = {};
const calls = [];
window.Plotly = {restyle(gd, u, idx) {
    calls.push(idx);
    idx.forEach((i, k) => { gd.data[i].marker.color = u['marker.color'][k];
                            gd.data[i].marker.line.color = u['marker.line.color'][k]; });
}};
const M = require(input.path);
const on = {}, dom = {};
const gd = {data: input.data,
    on(e, f) { (on[e] = on[e] || []).push(f); },
    removeListener(e, f) { on[e] = (on[e] || []).filter(x => x !== f); },
    addEventListener(e, f) { (dom[e] = dom[e] || []).push(f); }};
M.attach(gd); M.attach(gd);
const colors = () => gd.data.map(t => t.marker.color);
const hover = (c, p) => { on.plotly_hover.forEach(f => f({points: [{curveNumber: c, pointNumber: p}]})); return colors(); };
const out = {listeners: [on.plotly_hover.length, dom.mouseleave.length]};
out.sharedFirst = hover(1, 0);
out.zp = hover(1, 1);
out.shared = hover(2, 0);
out.again = hover(1, 1);
out.rs = hover(2, 1);
out.restyles = calls.length;
dom.mouseleave[0](); out.left = colors();
M.highlight(gd, 'zp'); out.count = colors(); M.highlight(gd, null);
const rsTrace = gd.data.pop(); M.highlight(gd, 'rs'); out.missing = colors();
const wait = () => new Promise(r => setTimeout(r, 200));
const unhover = () => on.plotly_unhover.forEach(f => f({}));
(async () => {
    gd.data.push(rsTrace);
    M.highlight(gd, null);
    out.unhoverListeners = on.plotly_unhover.length;
    hover(1, 1); unhover(); await wait(); out.empty = colors();        // onto the empty map
    hover(1, 1); unhover(); hover(1, 2); await wait(); out.next = colors();  // next member
    unhover(); hover(0, 0); await wait(); out.cluster = colors();      // onto a cluster marker
    console.log(JSON.stringify(out));
})();
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class HighlightTest(unittest.TestCase):
    def test_hover(self):
        cb = make()
        fig = cb.app.fns["show_tab_cluster_members"](
            1, "BOTH", go.Figure(go.Scatter(x=[1], y=[1], name="Merged PZWAV",
                                            marker=dict(color="red"))).to_dict(),
            None, 10, "compare", 0.5, False, "none")[1]
        run = subprocess.run(
            ["node", "-e", HARNESS], capture_output=True, text=True, timeout=60,
            input=json.dumps({"path": str(PKG / "ui" / "member_compare.js"),
                              "data": json.loads(go.Figure(fig).to_json())["data"]}))
        self.assertEqual(run.returncode, 0, run.stderr)
        got = json.loads(run.stdout)
        grey, own = "#c4c8cc", ["red", "#FF8C00", "#00BFFF"]
        zp, rs = ["red", "#FF8C00", grey], ["red", grey, "#00BFFF"]
        self.assertEqual(got["listeners"], [1, 1])
        self.assertEqual(got["sharedFirst"], own)
        for key in ("zp", "shared", "again", "next", "count"):
            self.assertEqual(got[key], zp, key)
        self.assertEqual(got["rs"], rs)
        self.assertEqual(got["restyles"], 2)  # only when the highlighted set changes
        self.assertEqual(got["unhoverListeners"], 1)
        for key in ("left", "empty", "cluster"):
            self.assertEqual(got[key], own, key)
        self.assertEqual(got["missing"], own[:2])  # the other set is not drawn


if __name__ == "__main__":
    unittest.main()
