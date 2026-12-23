"""
Browse mode, browser side.

- The layout has the header switch, the panel below the map (outside the view
  containers, so every view shows it), its table and controls, and the stores the
  server callbacks read and write.
- JS (node): which view a browsed cluster is shown in, which key targets count as
  typing, cvBrowseFocus in each view, the j / l keys, and the clientside callback
  that passes browse-focus-store on to cvBrowseFocus.
"""

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parents[1]
MENU_JS = PKG / "ui" / "cluster_context_menu.js"
UI_CALLBACKS = PKG / "callbacks" / "ui_callbacks.py"

BROWSE_IDS = (
    "browse-mode-switch",
    "browse-switch-wrap",
    "browse-panel",
    "browse-table",
    "browse-prev-btn",
    "browse-next-btn",
    "browse-summary",
    "browse-export-btn",
    "browse-export-download",
    "browse-state-store",
    "browse-focus-store",
    "browse-key-store",
    "plot-selection-store",
    "browse-focus-done",
)


def _components(node, found, parents=()):
    """id -> (component, ids of its ancestors)."""
    if isinstance(node, (list, tuple)):
        for child in node:
            _components(child, found, parents)
        return found
    if not hasattr(node, "to_plotly_json"):
        return found
    node_id = getattr(node, "id", None)
    if isinstance(node_id, str):
        found[node_id] = (node, parents)
        parents = parents + (node_id,)
    _components(getattr(node, "children", None), found, parents)
    _components(getattr(node, "label", None), found, parents)
    return found


class BrowseLayoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from cluster_visualization.ui.layout import AppLayout

        cls.found = _components(AppLayout.create_layout(), {})

    def test_ids_exist(self):
        missing = [i for i in BROWSE_IDS if i not in self.found]
        self.assertEqual(missing, [])

    def test_switch_off_and_panel_hidden(self):
        self.assertIs(self.found["browse-mode-switch"][0].value, False)
        self.assertEqual(self.found["browse-panel"][0].style, {"display": "none"})

    def test_switch_sits_with_the_view_buttons(self):
        _switch, parents = self.found["browse-switch-wrap"]
        view_group_parents = self.found["view-mode-btn-group"][1]
        self.assertEqual(parents, view_group_parents)

    def test_panel_is_outside_every_view_container(self):
        _panel, parents = self.found["browse-panel"]
        for view in ("plotly-view-container", "globe-view-container", "aladin-view-container"):
            self.assertNotIn(view, parents)
        for child in ("browse-table", "browse-prev-btn", "browse-next-btn", "browse-summary",
                      "browse-export-btn"):
            self.assertIn("browse-panel", self.found[child][1])

    def test_table_sorts_and_pages_on_the_server(self):
        table = self.found["browse-table"][0]
        self.assertEqual(table.sort_action, "custom")
        self.assertEqual(table.sort_mode, "single")
        self.assertEqual(table.sort_by, [{"column_id": "SNR_CLUSTER", "direction": "desc"}])
        self.assertEqual(table.page_action, "custom")
        self.assertEqual((table.page_size, table.page_current, table.page_count), (15, 0, 0))
        self.assertEqual((table.data, table.columns), ([], []))

    def test_every_row_of_a_page_is_visible(self):
        """No vertical scroll inside the table: it could hide the highlighted row"""
        style = self.found["browse-table"][0].style_table
        for prop in ("height", "maxHeight", "overflowY"):
            self.assertNotIn(prop, style)

    def test_buttons_name_their_keys(self):
        self.assertIn("(j)", self.found["browse-prev-btn"][0].title)
        self.assertIn("(l)", self.found["browse-next-btn"][0].title)


def _focus_callback_js():
    """The browse-focus-store clientside function from callbacks/ui_callbacks.py."""
    match = re.search(r'"""\s*(function\(focus, viewMode\).*?)"""', UI_CALLBACKS.read_text(), re.S)
    assert match, "browse focus clientside callback not found"
    return match.group(1)


def _panel_callback_js():
    match = re.search(r'"""\s*(function\(on\).*?)"""', UI_CALLBACKS.read_text(), re.S)
    assert match, "browse panel clientside callback not found"
    return match.group(1)


JS_HARNESS = r"""
const [menuPath, focusCb, panelCb] = process.argv.slice(-3);
const listeners = {};
const calls = [];
const gd = {_fullLayout: {_size: {w: 400, h: 400}}, offsetParent: {},
            classList: {contains: () => true}, once: (ev, fn) => calls.push(['once', ev])};
global.document = {
    addEventListener: (type, fn) => { (listeners[type] = listeners[type] || []).push(fn); },
    getElementById: (id) => (id === 'cluster-plot' ? gd : null),
    querySelector: (sel) => (global.modalOpen && sel.indexOf('.modal.show') >= 0 ? {} : null),
};
global.window = {
    addEventListener: () => {},
    dash_clientside: {no_update: 'NU', set_props: (id, props) => calls.push(['set_props', id, props])},
    Plotly: {relayout: () => {}, Plots: {resize: () => Promise.resolve()}},
};
global.requestAnimationFrame = (fn) => fn();
const api = require(menuPath);
const w = global.window;
w.cvFocusCluster = (ra, dec) => { calls.push(['focus', ra, dec]); return true; };

function key(k, extra) {
    const prevented = [];
    const e = Object.assign({key: k, target: {tagName: 'DIV', closest: () => null},
                             preventDefault: () => prevented.push(k)}, extra || {});
    (listeners.keydown || []).forEach(fn => fn(e));
    return prevented.length > 0;
}
const el = (tagName, extra) => Object.assign({tagName, isContentEditable: false, closest: () => null}, extra || {});

const out = {
    targets: [['aladin', true], ['aladin', false], ['globe', true], ['globe', false],
              ['plotly', true], [undefined, false]].map(a => api.browseFocusTarget(a[0], a[1])),
    typing: [el('INPUT'), el('textarea'), el('SELECT'), el('DIV', {isContentEditable: true}),
             el('DIV', {closest: (s) => (s.indexOf('.dash-dropdown') >= 0 ? {} : null)}),
             el('DIV'), el('TD'), el('BUTTON'), null,
             el('INPUT', {type: 'checkbox'}), el('INPUT', {type: 'range'}), el('INPUT', {type: 'search'})]
             .map(api.isTypingTarget),
};

// Keys: nothing while Browse is off; l / j with Browse on; not with a modifier or in a field
calls.length = 0;
out.keyOff = key('l');
w.cvBrowseOn = true;
out.keyNext = key('l');
out.keyPrev = key('J');
out.keyCtrl = key('l', {ctrlKey: true});
out.keyField = key('l', {target: el('INPUT')});
out.keyArrow = key('ArrowDown');
out.keySwitch = key('l', {target: el('INPUT', {type: 'checkbox'})});
global.modalOpen = true;
out.keyModal = key('l');
global.modalOpen = false;
out.keyCalls = calls.filter(c => c[0] === 'set_props').map(c => [c[1], c[2].data.delta, typeof c[2].data.ts]);

// Map view: Zoom to cluster
calls.length = 0;
out.mapResult = w.cvBrowseFocus('54.5', -50.25, 'plotly');
out.mapCalls = calls.slice();

// Aladin view: Aladin moves at once, and the hidden map follows
calls.length = 0;
w.cvViewSettings = {aladin_enter_fov: 0.3};
w._aladinInstance = {gotoRaDec: (ra, dec) => calls.push(['goto', ra, dec]),
                     setFov: (f) => calls.push(['fov', f])};
w.cvBrowseFocus(10, 20, 'aladin');
out.aladinCalls = calls.slice();
w._aladinInstance = null;

// Bad coordinates: nothing happens
calls.length = 0;
out.badResult = w.cvBrowseFocus(NaN, 3, 'plotly');
out.badCalls = calls.length;

// The clientside callback passes the store on, and ignores empty / partial data
const focus = eval('(' + focusCb + ')');
const seen = [];
const saved = w.cvBrowseFocus;
w.cvBrowseFocus = (ra, dec, mode) => seen.push([ra, dec, mode]);
out.cbResults = [focus({id: 1, ra: 1.5, dec: -2, ts: 77}, 'aladin'), focus(null, 'plotly'),
                 focus({id: 2, ra: null, dec: 3}, 'plotly'), focus({ra: 'x', dec: 3}, 'plotly')];
out.cbSeen = seen;
w.cvBrowseFocus = saved;

const panel = eval('(' + panelCb + ')');
out.panel = [panel(true), panel(false)];

// Globe view: back to the map, then Zoom to cluster once it is shown
calls.length = 0;
w.cvBrowseFocus(30, -40, 'globe');
out.globeFirst = calls.slice();
out.handoffHeld = w._cvHandoffUntil > Date.now();
setTimeout(() => {
    out.globeLater = calls.slice();
    console.log(JSON.stringify(out));
}, 700);
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class BrowseJSTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        out = subprocess.run(
            ["node", "-e", JS_HARNESS, "--", str(MENU_JS), _focus_callback_js(), _panel_callback_js()],
            capture_output=True, text=True, timeout=60,
        )
        assert out.returncode == 0, out.stderr
        cls.r = json.loads(out.stdout)

    def test_focus_target_routing(self):
        self.assertEqual(self.r["targets"], ["aladin", "map", "globe", "globe", "map", "map"])

    def test_typing_targets(self):
        self.assertEqual(self.r["typing"], [True, True, True, True, True, False, False, False, False, False, False, True])

    def test_j_and_k_only_while_browsing_and_not_typing(self):
        self.assertFalse(self.r["keyOff"])
        self.assertTrue(self.r["keyNext"])
        self.assertTrue(self.r["keyPrev"])
        self.assertFalse(self.r["keyCtrl"])
        self.assertFalse(self.r["keyField"])
        self.assertFalse(self.r["keyArrow"])
        self.assertTrue(self.r["keySwitch"])  # focus left on the Browse switch
        self.assertFalse(self.r["keyModal"])
        self.assertEqual(self.r["keyCalls"], [["browse-key-store", 1, "number"],
                                              ["browse-key-store", -1, "number"],
                                              ["browse-key-store", 1, "number"]])

    def test_map_view_zooms_to_the_cluster(self):
        self.assertTrue(self.r["mapResult"])
        self.assertEqual(self.r["mapCalls"], [["focus", 54.5, -50.25]])

    def test_aladin_view_moves_aladin_and_the_map(self):
        self.assertEqual(self.r["aladinCalls"], [["goto", 10, 20], ["fov", 0.3], ["focus", 10, 20]])

    def test_bad_coordinates_do_nothing(self):
        self.assertFalse(self.r["badResult"])
        self.assertEqual(self.r["badCalls"], 0)

    def test_globe_view_switches_to_the_map_then_zooms(self):
        first = self.r["globeFirst"]
        self.assertIn(["set_props", "view-mode-store", {"data": "plotly"}], first)
        self.assertNotIn("focus", [c[0] for c in first])
        self.assertTrue(self.r["handoffHeld"])
        self.assertEqual([c for c in self.r["globeLater"] if c[0] == "focus"], [["focus", 30, -40]])

    def test_focus_callback(self):
        self.assertEqual(self.r["cbResults"], [77, "NU", "NU", "NU"])
        self.assertEqual(self.r["cbSeen"], [[1.5, -2, "aladin"]])

    def test_panel_callback(self):
        on, off = self.r["panel"]
        self.assertEqual(on, [{"display": "block"}, "browse-panel is-open"])
        self.assertEqual(off, [{"display": "none"}, "browse-panel"])


if __name__ == "__main__":
    unittest.main()
