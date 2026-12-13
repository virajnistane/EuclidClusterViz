"""
PHZ Analysis > Cluster data plots use the map area on screen (view-bounds-store), not
the figure's stored layout ranges (never updated by zoom/pan), and skip redraws when
nothing they show has changed; Refresh always redraws.
"""

import unittest
from types import SimpleNamespace
from unittest import mock

import dash
import numpy as np

from cluster_visualization.callbacks import phz_callbacks as phz_module
from cluster_visualization.callbacks.phz_callbacks import PHZCallbacks


class _CollectingApp:
    def __init__(self):
        self.callbacks = {}

    def callback(self, *args, **kwargs):
        def deco(func):
            self.callbacks[func.__name__] = func
            return func

        return deco

    def clientside_callback(self, *args, **kwargs):
        pass


def _merged():
    """Ten PZWAV clusters around RA 54.2, Dec -50.0."""
    rng = np.random.default_rng(1)
    rows = np.zeros(10, dtype=[
        ("ID_UNIQUE_CLUSTER", "i8"), ("RIGHT_ASCENSION_CLUSTER", "f8"),
        ("DECLINATION_CLUSTER", "f8"), ("SNR_CLUSTER", "f8"), ("Z_CLUSTER", "f8"),
        ("DET_CODE_NB", "i4"),
    ])
    rows["ID_UNIQUE_CLUSTER"] = np.arange(10)
    rows["RIGHT_ASCENSION_CLUSTER"] = 54.2 + rng.uniform(-0.1, 0.1, 10)
    rows["DECLINATION_CLUSTER"] = -50.0 + rng.uniform(-0.1, 0.1, 10)
    rows["SNR_CLUSTER"] = rng.uniform(4, 10, 10)
    rows["Z_CLUSTER"] = rng.uniform(0.2, 1.5, 10)
    rows["DET_CODE_NB"] = 2
    return rows


def _message(fig):
    annotations = fig.layout.annotations if hasattr(fig, "layout") else fig["layout"].get("annotations")
    return annotations[0].text if annotations else None


class ClusterDataViewportTest(unittest.TestCase):
    def setUp(self):
        self.phz = PHZCallbacks.__new__(PHZCallbacks)
        self.phz.app = _CollectingApp()
        self.phz.data_loader = SimpleNamespace(
            load_data=lambda alg: {"data_detcluster_mergedcat": _merged()}
        )
        self.phz._setup_cluster_data_callback()
        self.update = self.phz.app.callbacks["update_cluster_data_plots"]

    def run_cb(self, view, trigger="phz-inner-tabs", meta=None):
        ctx = SimpleNamespace(triggered=[{"prop_id": f"{trigger}.value", "value": 1}])
        with mock.patch.object(phz_module.dash, "callback_context", ctx):
            return self.update(
                "phz-cluster-subtab", 0, 20, meta or {"algorithm": "PZWAV", "rendered_at": 1.0},
                {"view": view, "sent": view}, "PZWAV", [0, 100], [0, 100], [0, 3], None, None,
            )

    def test_counts_clusters_in_the_view_on_screen(self):
        z_fig, _ = self.run_cb([54.0, 54.4, -50.2, -49.8])
        self.assertIsNone(_message(z_fig))  # a real plot, not the "no clusters" hint

    def test_view_elsewhere_has_no_clusters(self):
        z_fig, _ = self.run_cb([1.5, 3.5, 0.5, 2.5])
        self.assertEqual(_message(z_fig), "No clusters in current viewport")

    def test_no_zoom_window_uses_whole_catalog(self):
        z_fig, _ = self.run_cb(None)
        self.assertIsNone(_message(z_fig))

    def test_identical_trigger_is_skipped_and_refresh_redraws(self):
        view = [54.0, 54.4, -50.2, -49.8]
        self.run_cb(view)
        self.assertEqual(self.run_cb(view, trigger="rendered-meta-store"),
                         (dash.no_update, dash.no_update))
        self.assertIsNot(self.run_cb(view, trigger="phz-cluster-refresh-btn")[0], dash.no_update)
        # A pan to a new area, or a new render, redraws
        self.assertIsNot(self.run_cb([54.1, 54.5, -50.2, -49.8])[0], dash.no_update)
        self.assertIsNot(self.run_cb([54.1, 54.5, -50.2, -49.8],
                                     meta={"algorithm": "PZWAV", "rendered_at": 2.0})[0],
                         dash.no_update)

    def test_view_bounds_parsing(self):
        self.assertEqual(PHZCallbacks._view_bounds({"view": [54.4, 54.0, -49.8, -50.2]}),
                         (54.0, 54.4, -50.2, -49.8))
        for bad in (None, {}, {"view": None}, {"view": [1, 2]}, {"view": ["a", 1, 2, 3]}):
            self.assertIsNone(PHZCallbacks._view_bounds(bad))


if __name__ == "__main__":
    unittest.main()
