"""
The fixed-aspect map's RA scale follows the Dec of the view.

Browsing or zooming to a cluster far from the catalog's median Dec used to shrink the
plot: the ranges were sized for cos(dec of the cluster) while the axis ratio stayed at
cos(median Dec of the render), and Plotly (constrain="domain") shrank the plot area to
honour both. Now:
- the axes use constrain="range" (a mismatch widens a range, the plot keeps its size);
- scaleratio = cos(Dec of the view) in renders that keep a zoom (preserve_zoom_state),
  in the viewport patch (_view_mid_dec), in Zoom to cluster (cvFocusCluster) and in the
  map's settle step.
"""

import json
import math
import shutil
import subprocess
import unittest
from pathlib import Path

import plotly.graph_objs as go

from cluster_visualization.callbacks.main_plot import MainPlotCallbacks
from cluster_visualization.src.visualization.figures import FigureManager, scaleratio_for_dec

PKG = Path(__file__).resolve().parents[1]
MENU_JS = PKG / "ui" / "cluster_context_menu.js"


class ScaleRatioTest(unittest.TestCase):
    def test_cos_dec_with_guards(self):
        self.assertAlmostEqual(scaleratio_for_dec(0), 1.0)
        self.assertAlmostEqual(scaleratio_for_dec(-60), 0.5)
        self.assertAlmostEqual(scaleratio_for_dec(60), 0.5)
        self.assertEqual(scaleratio_for_dec(90), 1e-3)
        self.assertEqual(scaleratio_for_dec(None), 1.0)
        self.assertEqual(scaleratio_for_dec(float("nan")), 1.0)

    def test_fixed_aspect_axes_constrain_range(self):
        x, y = FigureManager()._get_axis_config(False, dec_center=-60)
        self.assertEqual(x["constrain"], "range")
        self.assertEqual(y["constrain"], "range")
        self.assertAlmostEqual(x["scaleratio"], 0.5)

    def _fixed_fig(self, dec_center=-48.0):
        fm = FigureManager()
        return fm, fm.create_figure([go.Scattergl(x=[62.8], y=[dec_center])], "PZWAV", free_aspect_ratio=False)

    def test_kept_zoom_sets_ratio_for_view_dec(self):
        fm, fig = self._fixed_fig(-48.0)
        self.assertAlmostEqual(fig.layout.xaxis.scaleratio, math.cos(math.radians(-48.0)))
        relayout = {"xaxis.range[0]": 43.8, "xaxis.range[1]": 43.4,
                    "yaxis.range[0]": -61.0, "yaxis.range[1]": -60.7}
        fm.preserve_zoom_state(fig, relayout)
        self.assertAlmostEqual(fig.layout.xaxis.scaleratio, math.cos(math.radians(-60.85)))

    def test_ratio_untouched_without_view_or_free_aspect(self):
        fm, fig = self._fixed_fig(-48.0)
        before = fig.layout.xaxis.scaleratio
        FigureManager.match_scaleratio_to_view(fig)  # no y range kept
        self.assertEqual(fig.layout.xaxis.scaleratio, before)

        free = fm.create_figure([go.Scattergl(x=[1], y=[-60])], "PZWAV", free_aspect_ratio=True)
        free.update_yaxes(range=[-61, -60])
        FigureManager.match_scaleratio_to_view(free)
        self.assertIsNone(free.layout.xaxis.scaleratio)

    def test_view_mid_dec(self):
        self.assertAlmostEqual(MainPlotCallbacks._view_mid_dec({"view": [43.8, 43.4, -61.0, -60.7]}), -60.85)
        self.assertIsNone(MainPlotCallbacks._view_mid_dec({"view": None}))
        self.assertIsNone(MainPlotCallbacks._view_mid_dec(None))
        self.assertIsNone(MainPlotCallbacks._view_mid_dec({"view": [1, 2, "x", 3]}))


JS_HARNESS = r"""
const menuPath = process.argv[process.argv.length - 1];
const relayouts = [];
const gd = {_fullLayout: {_size: {w: 800, h: 600}, xaxis: {scaleanchor: 'y', scaleratio: 0.66}},
            classList: {contains: () => true}};
global.document = {
    addEventListener: () => {},
    getElementById: (id) => (id === 'cluster-plot' ? gd : null),
    querySelector: () => null,
};
global.window = {addEventListener: () => {}, Plotly: {relayout: (g, upd) => relayouts.push(upd)}};
global.requestAnimationFrame = (fn) => fn();
const api = require(menuPath);
const w = global.window;
const out = {ratios: [0, -60, 60, 90].map(api.scaleRatioForDec)};
w.cvFocusCluster(43.6, -60.858);
out.fixed = relayouts[0];
gd._fullLayout.xaxis = {};  // free aspect: no ratio sent
w.cvFocusCluster(43.6, -60.858);
out.free = relayouts[1];
out.windowRatio = typeof w.cvScaleRatio;
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class FocusScaleRatioJSTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        out = subprocess.run(
            ["node", "-e", JS_HARNESS, "--", str(MENU_JS)],
            capture_output=True, text=True, timeout=60,
        )
        assert out.returncode == 0, out.stderr
        cls.r = json.loads(out.stdout)

    def test_js_ratio_matches_python(self):
        for got, dec in zip(self.r["ratios"], [0, -60, 60, 90]):
            self.assertAlmostEqual(got, scaleratio_for_dec(dec))
        self.assertEqual(self.r["windowRatio"], "function")

    def test_focus_sends_ratio_that_fits_the_ranges(self):
        upd = self.r["fixed"]
        ratio = upd["xaxis.scaleratio"]
        self.assertAlmostEqual(ratio, math.cos(math.radians(-60.858)))
        # Ranges in screen units (RA span x ratio : Dec span) match the 800 x 600 plot area
        ra_span = upd["xaxis.range[0]"] - upd["xaxis.range[1]"]
        dec_span = upd["yaxis.range[1]"] - upd["yaxis.range[0]"]
        self.assertAlmostEqual(ra_span * ratio / dec_span, 800 / 600, places=6)

    def test_free_aspect_sends_no_ratio(self):
        self.assertNotIn("xaxis.scaleratio", self.r["free"])
        self.assertIn("xaxis.range[0]", self.r["free"])


if __name__ == "__main__":
    unittest.main()
