"""Cluster members: the RADIUS_ZP / RADIUS_RS circles have legend entries."""

import unittest
from types import SimpleNamespace

import plotly.graph_objs as go

from cluster_visualization.callbacks.cluster_modal_callbacks import ClusterModalCallbacks


def _shapes(record, existing=None):
    fake = SimpleNamespace(selected_cluster={"ra": 43.6, "dec": -60.86, "merged_record": record})
    return ClusterModalCallbacks._build_radius_shapes(fake, existing or [])


class MemberRadiusLegendTest(unittest.TestCase):
    def test_both_circles_named_in_legend(self):
        shapes = _shapes({"RADIUS_ZP": 1.5, "RADIUS_RS": 2.25})
        circles = [s for s in shapes if s["type"] == "circle"]
        self.assertEqual([s["name"] for s in circles], ["Radius ZP (1.50′)", "Radius RS (2.25′)"])
        self.assertTrue(all(s["showlegend"] for s in circles))
        go.Figure(layout=dict(shapes=shapes))  # valid Plotly shape properties

    def test_missing_radius_has_no_entry_and_old_circles_replaced(self):
        old = _shapes({"RADIUS_ZP": 1.0, "RADIUS_RS": 1.0}, [{"type": "rect"}])
        shapes = _shapes({"RADIUS_ZP": float("nan"), "RADIUS_RS": 3.0}, old)
        self.assertEqual([s.get("name") for s in shapes], [None, "Radius RS (3.00′)"])


if __name__ == "__main__":
    unittest.main()
