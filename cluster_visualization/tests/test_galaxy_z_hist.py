"""
Galaxy z histogram (PHZ Analysis > Galaxy z).

- Python: the sub-tab and its controls in the layout; CATRED tile / box and member traces
  carry their PHZ_MEDIAN in meta (kept when traces are rebuilt); the page inlines the
  script; the clientside callback is registered.
- JS (node): which traces count and how they are clipped to the view; the figure (shared
  bins, Z_CLUSTER line only for a selected cluster, log y, empty state).
"""

import json
import math
import shutil
import subprocess
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parents[1]
HIST_JS = PKG / "ui" / "galaxy_z_hist.js"


def _components(node, found, parents=()):
    """id -> (component, ids of its ancestors); dbc.Tab tab_ids count as ids too."""
    if isinstance(node, (list, tuple)):
        for child in node:
            _components(child, found, parents)
        return found
    if not hasattr(node, "to_plotly_json"):
        return found
    node_id = getattr(node, "id", None) or getattr(node, "tab_id", None)
    if isinstance(node_id, str):
        found[node_id] = (node, parents)
        parents = parents + (node_id,)
    _components(getattr(node, "children", None), found, parents)
    return found


class GalaxyZLayoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from cluster_visualization.ui.layout import AppLayout

        cls.found = _components(AppLayout.create_layout(), {})

    def test_sub_tab_and_controls(self):
        for cid in ("phz-galaxy-subtab", "phz-galaxy-z-plot", "phz-galaxy-nbins-slider",
                    "phz-galaxy-logy-switch", "phz-galaxy-z-done"):
            self.assertIn(cid, self.found, cid)
        _tab, parents = self.found["phz-galaxy-subtab"]
        self.assertIn("phz-inner-tabs", parents)
        _plot, parents = self.found["phz-galaxy-z-plot"]
        self.assertIn("phz-galaxy-subtab", parents)

    def test_page_inlines_script(self):
        source = (PKG / "src" / "cluster_dash_app.py").read_text()
        self.assertIn('"galaxy_z_hist.js"', source)
        self.assertIn("{galaxy_z_js}", source)


class PhzMetaTest(unittest.TestCase):
    def test_phz_meta_nan_to_none(self):
        from cluster_visualization.src.visualization.trace_registry import phz_meta

        self.assertEqual(phz_meta([0.5, float("nan"), "0.7", None, float("inf")]),
                         {"phz_median": [0.5, None, 0.7, None, None]})
        self.assertIsNone(phz_meta(None))

    def _catred_data(self):
        return {
            "ra": [10.0, 10.1], "dec": [0.0, 0.1],
            "phz_mode_1": [0.4, 0.5], "phz_median": [0.45, float("nan")],
            "phz_70_int": [[0.3, 0.6], [0.4, 0.7]], "phz_pdf": [[0.1, 0.2], [0.3, 0.4]],
            "trace_marker_size": [8, 8], "trace_marker_color": ["#ff8800", "#ff8800"],
        }

    def test_catred_tile_and_box_traces_carry_phz(self):
        from cluster_visualization.src.visualization.traces import TraceCreator

        tc = TraceCreator()
        traces = []
        tc._add_manual_catred_traces(traces, False, False, self._catred_data(), True)
        tc._add_catred_box_trace(traces, False, False, self._catred_data())
        self.assertEqual([t.name for t in traces],
                         ["CATRED Unmasked - MER Tile", "CATRED Unmasked - Boxed"])
        for t in traces:
            self.assertEqual(t.meta, {"phz_median": [0.45, None]})

    def test_rebuilt_traces_keep_meta(self):
        from cluster_visualization.src.visualization.trace_registry import (
            _reconstruct_catred, _reconstruct_members,
        )

        meta = {"phz_median": [0.3, None]}
        catred = _reconstruct_catred({"name": "CATRED Masked - MER Tile", "x": [1, 2], "y": [3, 4],
                                      "meta": meta})
        members = _reconstruct_members({"name": "Members (ID 7)", "x": [1, 2], "y": [3, 4],
                                        "meta": meta})
        self.assertEqual(catred.meta, meta)
        self.assertEqual(members.meta, meta)

    def test_members_trace_carries_phz(self):
        import numpy as np

        from cluster_visualization.callbacks.cluster_modal_callbacks import ClusterModalCallbacks

        cb = ClusterModalCallbacks.__new__(ClusterModalCallbacks)
        trace = cb._build_members_trace(np.array([1.0, 2.0]), np.array([3.0, 4.0]), 7,
                                        pmem_zp=[0.9, 0.8], pmem_rs=[0.1, 0.2],
                                        phz_median=[0.61, float("nan")])
        self.assertEqual(trace.meta, {"phz_median": [0.61, None]})
        self.assertEqual([list(c) for c in trace.customdata],
                         [["0.900", "0.100", "0.610"], ["0.800", "0.200", "N/A"]])
        self.assertIn("PHZ_MEDIAN", trace.hovertemplate)
        # Without PHZ values: no meta, as before
        bare = cb._build_members_trace(np.array([1.0]), np.array([3.0]), 7)
        self.assertIsNone(bare.meta)


class GalaxyZCallbackTest(unittest.TestCase):
    def test_callback_registered(self):
        from cluster_visualization.callbacks.phz_callbacks import PHZCallbacks

        class _App:
            def __init__(self):
                self.clientside = []

            def clientside_callback(self, js, *deps, **kw):
                self.clientside.append((js, deps, kw))

        app = _App()
        phz = PHZCallbacks.__new__(PHZCallbacks)
        phz.app = app
        phz._setup_galaxy_z_callback()
        js, deps, _kw = app.clientside[0]
        self.assertIn("cvGalaxyZ.refresh", js)
        ids = [(d.component_id, d.component_property) for d in deps]
        self.assertEqual(ids[0], ("phz-galaxy-z-done", "data"))
        for dep in (("phz-inner-tabs", "active_tab"), ("cluster-plot", "relayoutData"),
                    ("cluster-plot", "restyleData"), ("cluster-plot", "figure"),
                    ("selected-cluster-merged-record", "data")):
            self.assertIn(dep, ids)


JS_HARNESS = r"""
const api = require(process.argv[process.argv.length - 1]);
const tiles = {name: 'CATRED Masked - MER Tile (3 points, threshold=0.8)', x: [10.0, 10.2, 11.5],
               y: [0.0, 0.1, 0.0], meta: {phz_median: [0.5, 0.7, 0.9]},
               marker: {color: 'rgba(100, 100, 100, 0)', line: {color: 'black'}}};
const box = {name: 'CATRED Unmasked - Boxed', x: [10.1, 10.1, 10.1], y: [0.05, 0.05, 0.05],
             meta: {phz_median: [0.3, null, 'x']}, marker: {line: {color: '#ff8800'}}};
const members = {name: 'Members (ID 42)', x: [10.05], y: [0.02], meta: {phz_median: [0.61]},
                 marker: {color: '#123456'}};
const hidden = {name: 'CATRED Unmasked - Boxed', visible: 'legendonly', x: [10.1], y: [0.0],
                meta: {phz_median: [2.0]}};
const catalog = {name: 'CATRED near DESI', x: [10.1], y: [0.0],
                 meta: {kind: 'catalog_match', phz_median: [1.0]}};
const noMeta = {name: 'Members (ID 9)', x: [10.1], y: [0.0]};
const cluster = {name: 'Merged PZWAV', x: [10.1], y: [0.0], customdata: [1]};
const data = [members, tiles, box, hidden, catalog, noMeta, cluster];
// RA axis reversed on the map: [max, min]
const series = api.collectSeries(data, [10.5, 9.5], [-0.5, 0.5]);
const all = api.collectSeries(data, null, null);
const rec = {Z_CLUSTER: 0.75, ID_UNIQUE_CLUSTER: 1234};
const fig = api.buildFigure(series, rec, 10, false, 'RA 9.5–10.5°');
const noSel = api.buildFigure(series, null, 10, true, '');
const nanSel = api.buildFigure(series, {Z_CLUSTER: null}, 10, false, '');
const empty = api.buildFigure([], rec, 10, false, '');
console.log(JSON.stringify({series, all, fig, noSel, nanSel, empty}));
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class GalaxyZJSTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        out = subprocess.run(["node", "-e", JS_HARNESS, "--", str(HIST_JS)],
                             capture_output=True, text=True, timeout=60)
        assert out.returncode == 0, out.stderr
        cls.r = json.loads(out.stdout)

    def test_series_in_view(self):
        s = self.r["series"]
        # Ordered tiles, box, members; hidden, catalog, meta-less and cluster traces skipped
        self.assertEqual([x["label"] for x in s], ["CATRED MER tiles", "CATRED box", "Members (ID 42)"])
        self.assertEqual(s[0]["values"], [0.5, 0.7])       # RA 11.5 is outside the view
        self.assertEqual(s[1]["values"], [0.3])            # null and 'x' dropped
        self.assertEqual(s[2]["values"], [0.61])
        self.assertEqual([x["color"] for x in s], ["black", "#ff8800", "#123456"])

    def test_no_range_keeps_every_point(self):
        self.assertEqual(self.r["all"][0]["values"], [0.5, 0.7, 0.9])

    def test_shared_bins_and_cluster_line(self):
        fig = self.r["fig"]
        self.assertEqual(len(fig["data"]), 3)
        bins = [t["xbins"] for t in fig["data"]]
        self.assertTrue(all(b == bins[0] for b in bins))
        self.assertAlmostEqual(bins[0]["start"], 0.3)
        self.assertAlmostEqual(bins[0]["size"], (0.75 - 0.3) / 10)  # widened to Z_CLUSTER
        self.assertEqual(fig["layout"]["barmode"], "overlay")
        self.assertEqual(fig["data"][0]["name"], "CATRED MER tiles (2)")
        line = fig["layout"]["shapes"][0]
        self.assertEqual((line["x0"], line["x1"]), (0.75, 0.75))
        self.assertEqual(fig["layout"]["annotations"][0]["text"], "Z_CLUSTER = 0.750 (ID 1234)")
        self.assertIn("4 galaxies", fig["layout"]["title"]["text"])
        self.assertEqual(fig["layout"]["yaxis"]["type"], "linear")

    def test_no_line_without_selected_cluster(self):
        for key in ("noSel", "nanSel"):
            self.assertEqual(self.r[key]["layout"]["shapes"], [], key)
            self.assertEqual(self.r[key]["layout"]["annotations"], [], key)
        self.assertEqual(self.r["noSel"]["layout"]["yaxis"]["type"], "log")
        self.assertTrue(math.isclose(self.r["noSel"]["data"][0]["xbins"]["size"], (0.7 - 0.3) / 10))

    def test_empty_state(self):
        empty = self.r["empty"]
        self.assertEqual(empty["data"], [])
        self.assertIn("No CATRED galaxies or members in view", empty["layout"]["annotations"][0]["text"])


if __name__ == "__main__":
    unittest.main()
