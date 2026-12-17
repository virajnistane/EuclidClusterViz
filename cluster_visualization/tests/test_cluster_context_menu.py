"""
Right-click cluster menu, Zoom to cluster and the zoom-level Aladin gate.

- [view] aladin_enter_fov is read from the config and kept in a sane range.
- The layout has the zoom cue and the stores the menu writes to.
- A tag chosen in the menu tags the cluster it names (resolved from the point, not
  from the current selection), sets the tag without toggling, and "none" removes it.
- JS (node): the cue states, the Zoom to cluster ranges, the cluster-trace test, and
  the overlay callback's gate (any number of clusters, decided by the map width).
"""

import configparser
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from cluster_visualization.callbacks import cluster_modal_callbacks as cmc
from cluster_visualization.callbacks.cluster_modal_callbacks import ClusterModalCallbacks
from cluster_visualization.src.config import Config
from cluster_visualization.src.visualization import sky_overview as so

PKG = Path(__file__).resolve().parents[1]
MENU_JS = PKG / "ui" / "cluster_context_menu.js"
STYLE_JS = PKG / "ui" / "marker_style.js"
UI_CALLBACKS = PKG / "callbacks" / "ui_callbacks.py"


class _CollectingApp:
    """Stand-in Dash app that keeps server callbacks by function name."""

    def __init__(self):
        self.callbacks = {}

    def callback(self, *args, **kwargs):
        def deco(func):
            self.callbacks[func.__name__] = func
            return func

        return deco

    def clientside_callback(self, *args, **kwargs):
        pass


def _config(text):
    cfg = Config.__new__(Config)
    cfg.config_parser = configparser.ConfigParser()
    cfg.config_parser.read_string(text)
    return cfg


class AladinFovSettingTest(unittest.TestCase):
    def test_default_and_override(self):
        self.assertEqual(_config("[view]\n").get_globe_settings()["aladin_enter_fov"], 0.25)
        got = _config("[view]\naladin_enter_fov = 0.5\n").get_globe_settings()
        self.assertEqual(got["aladin_enter_fov"], 0.5)
        got = _config("[view]\naladin_enter_fov = -1\n").get_globe_settings()
        self.assertEqual(got["aladin_enter_fov"], 0.25)

    def test_configure_globe_keeps_it_in_range(self):
        saved = dict(so.GLOBE_SETTINGS)
        try:
            so.configure_globe(aladin_enter_fov=0.1)
            self.assertEqual(so.GLOBE_SETTINGS["aladin_enter_fov"], 0.1)
            so.configure_globe(aladin_enter_fov=1e-6)
            self.assertEqual(so.GLOBE_SETTINGS["aladin_enter_fov"], 0.005)
            so.configure_globe(aladin_enter_fov=50)
            self.assertEqual(so.GLOBE_SETTINGS["aladin_enter_fov"], 5.0)
        finally:
            so.GLOBE_SETTINGS.clear()
            so.GLOBE_SETTINGS.update(saved)


def _components(node, found):
    if isinstance(node, (list, tuple)):
        for child in node:
            _components(child, found)
        return found
    if not hasattr(node, "to_plotly_json"):
        return found
    node_id = getattr(node, "id", None)
    if isinstance(node_id, str):
        found[node_id] = node
    _components(getattr(node, "children", None), found)
    _components(getattr(node, "label", None), found)
    return found


class LayoutTest(unittest.TestCase):
    def test_cue_and_menu_stores_exist(self):
        from cluster_visualization.ui.layout import AppLayout

        found = _components(AppLayout.create_layout(), {})
        for component_id in ("aladin-zoom-cue", "cluster-context-tag", "cluster-context-mirror"):
            self.assertIn(component_id, found)
        self.assertEqual(
            found["sky-view-settings"].data["aladin_enter_fov"], so.GLOBE_SETTINGS["aladin_enter_fov"]
        )


class ContextMenuTagTest(unittest.TestCase):
    RECORDS = {
        42: {"ID_UNIQUE_CLUSTER": 42, "RIGHT_ASCENSION_CLUSTER": 54.2, "DECLINATION_CLUSTER": -50.1},
        7: {"ID_UNIQUE_CLUSTER": 7, "RIGHT_ASCENSION_CLUSTER": 54.0, "DECLINATION_CLUSTER": -50.0},
    }

    def setUp(self):
        self.cb = ClusterModalCallbacks.__new__(ClusterModalCallbacks)
        self.cb.app = _CollectingApp()
        self.resolved = []

        def resolve(point, algorithm):
            self.resolved.append((point, algorithm))
            row = point.get("customdata") or []
            return self.RECORDS.get(row[3] if len(row) > 3 else None), "test"

        self.cb._resolve_merged_record_for_click = resolve
        self.cb._setup_cluster_tagging_callbacks()
        self.tag = self.cb.app.callbacks["tag_selected_cluster"]

    def fire(self, tag, cluster_id, rows=None, selected=None):
        payload = {"tag": tag, "ts": 1, "point": {"x": 54.2, "y": -50.1, "customdata": cluster_id,
                                                   "curveNumber": 3, "pointNumber": 0}}
        ctx = SimpleNamespace(triggered=[{"prop_id": "cluster-context-tag.data", "value": payload}])
        with mock.patch.object(cmc, "callback_context", ctx):
            return self.tag(None, None, None, None, payload, None, "", selected, rows or [], "PZWAV")

    def test_tags_the_named_cluster_not_the_selection(self):
        rows, _summary, _alert, message = self.fire("bad", 42, selected=self.RECORDS[7])
        self.assertEqual([(r["ID_UNIQUE_CLUSTER"], r["cluster_tag"]) for r in rows], [(42, "bad")])
        self.assertIn("42", message)
        point, algorithm = self.resolved[-1]
        self.assertEqual(point["customdata"], [None, None, None, 42])
        self.assertEqual(algorithm, "PZWAV")

    def test_same_tag_again_keeps_it_and_none_removes_it(self):
        rows = self.fire("good", 42)[0]
        rows = self.fire("good", 42, rows=rows)[0]
        self.assertEqual([r["cluster_tag"] for r in rows], ["good"])
        rows = self.fire("none", 42, rows=rows)[0]
        self.assertEqual(rows, [])

    def test_unresolved_cluster_is_not_tagged(self):
        rows, _summary, _alert, message = self.fire("good", 999)
        self.assertIs(rows, cmc.dash.no_update)
        self.assertIn("can't be tagged", message)


def _overlay_callback_js():
    """The zoom gate / overlay clientside function from callbacks/ui_callbacks.py."""
    source = UI_CALLBACKS.read_text()
    match = re.search(
        r'"""\s*(function\(relayoutData, viewMode, figure, survey, maskHipsPath, settings\).*?)"""',
        source, re.S,
    )
    assert match, "overlay clientside callback not found"
    return match.group(1)


JS_HARNESS = r"""
const [menuPath, stylePath, overlay] = process.argv.slice(-3);
const api = require(menuPath);
global.window = {dash_clientside: {no_update: 'NU'}, cvAladinCue: api.aladinCue,
                 cvMarkerStyle: require(stylePath)};
const gate = eval('(' + overlay + ')');
function fig(xr, yr, data) { return {layout: {xaxis: {range: xr}, yaxis: {range: yr}}, data: data || []}; }
const cluster = {name: 'Merged PZWAV (3 clusters)', x: [54.1, 54.12, 54.14], y: [-50.0, -50.01, -50.02],
                 customdata: [1, 2, 3]};
const out = {
    cue: [0.1, 0.25, 0.2502, 0.5, 1.0, 1.01].map(f => api.aladinCue(f, 0.25)),
    ranges: api.focusRanges(54.0, -60.0, 0.25, 2.0),
    square: api.focusRanges(10.0, 0.0, 0.2, 1.0),
    isCluster: ['Merged PZWAV (3 clusters)', 'AMICO', 'CATRED masked', 'Members (ID 4)',
                'Mask overlay', 'Merged near CATRED'].map(n => api.isClusterTrace({name: n})),
    outline: api.isClusterTrace({name: 'Merged', meta: {outline: true}}),
    ids: [api.clusterId({customdata: 12.0}), api.clusterId({customdata: [1, 2, 3, 77]}),
          api.clusterId({customdata: null})],
    // Narrow view, three clusters: open; wide view: closed and no cue; empty narrow sky: open
    narrow: gate(null, 'plotly', fig([54.2, 54.0], [-50.1, -49.9], [cluster]), null, null, {aladin_enter_fov: 0.25}),
    wide: gate(null, 'plotly', fig([56, 52], [-52, -48], [cluster]), null, null, {aladin_enter_fov: 0.25}),
    near: gate(null, 'plotly', fig([54.6, 54.0], [-50.3, -49.7], []), null, null, {aladin_enter_fov: 0.25}),
    empty: gate(null, 'plotly', fig([10.1, 10.0], [0.0, 0.1], []), null, null, {aladin_enter_fov: 0.25}),
};
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class ContextMenuJSTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        out = subprocess.run(
            ["node", "-e", JS_HARNESS, "--", str(MENU_JS), str(STYLE_JS), _overlay_callback_js()],
            capture_output=True, text=True, timeout=60,
        )
        assert out.returncode == 0, out.stderr
        cls.r = json.loads(out.stdout)

    def test_cue_states(self):
        states = [c["state"] for c in self.r["cue"]]
        self.assertEqual(states, ["available", "available", "available", "approaching",
                                  "approaching", "hidden"])
        approaching = self.r["cue"][3]
        self.assertEqual(approaching["text"], "View 0.50° · zoom to 0.25° for Aladin view")
        self.assertAlmostEqual(approaching["progress"], 0.5, places=3)
        self.assertEqual(self.r["cue"][4]["progress"], 0)

    def test_focus_ranges_keep_centre_and_width(self):
        rg = self.r["ranges"]  # dec -60: cos = 0.5, plot twice as wide as tall
        self.assertAlmostEqual((rg["x"][0] + rg["x"][1]) / 2, 54.0)
        self.assertGreater(rg["x"][0], rg["x"][1])  # RA axis reversed
        self.assertAlmostEqual((rg["x"][0] - rg["x"][1]) * 0.5, 0.25)
        self.assertAlmostEqual(rg["y"][1] - rg["y"][0], 0.125)
        sq = self.r["square"]
        self.assertAlmostEqual(sq["x"][0] - sq["x"][1], 0.2)
        self.assertAlmostEqual(sq["y"][1] - sq["y"][0], 0.2)

    def test_cluster_traces_only(self):
        self.assertEqual(self.r["isCluster"], [True, True, False, False, False, False])
        self.assertFalse(self.r["outline"])
        self.assertEqual(self.r["ids"], [12, 77, None])

    def test_gate_follows_map_width_not_cluster_count(self):
        disabled, options, overlay, text, cls, style = self.r["narrow"]
        self.assertFalse(disabled)
        self.assertFalse(options[1]["disabled"])
        self.assertEqual(cls, "aladin-zoom-cue is-available")
        self.assertEqual([len(layer["pts"]) for layer in overlay["layers"]], [3])

        disabled, options, _overlay, text, cls, style = self.r["wide"]
        self.assertTrue(disabled)
        self.assertTrue(options[1]["disabled"])
        self.assertEqual(style, {"display": "none"})

        disabled, _options, _overlay, text, cls, style = self.r["near"]
        self.assertTrue(disabled)
        self.assertEqual(cls, "aladin-zoom-cue is-approaching")
        self.assertIn("zoom to 0.25°", text)
        self.assertIn("--cue-progress", style)

        self.assertFalse(self.r["empty"][0])


if __name__ == "__main__":
    unittest.main()
