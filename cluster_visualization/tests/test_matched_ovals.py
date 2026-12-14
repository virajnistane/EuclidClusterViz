"""
Matched-cluster switch: its hint says it needs both catalogs, and the ovals follow the
view (they cover the rows sent to the browser, not the last relayout event).
"""

import unittest
from unittest import mock

import numpy as np

from cluster_visualization.src.visualization.traces import TraceCreator
from cluster_visualization.ui.sidebar_sections import (
    MATCHING_NEEDS_BOTH_HINT,
    MATCHING_READY_HINT,
    SidebarSections,
)

DTYPE = [
    ("ID_UNIQUE_CLUSTER", "i8"),
    ("CROSS_ID_CLUSTER", "f8"),
    ("RIGHT_ASCENSION_CLUSTER", "f8"),
    ("DECLINATION_CLUSTER", "f8"),
    ("SNR_CLUSTER", "f8"),
]


def _pairs(ras, dec=-50.0):
    """PZWAV rows cross-matched to AMICO rows 0.01° away, one pair per RA."""
    n = len(ras)
    amico = np.zeros(n, dtype=DTYPE)
    amico["ID_UNIQUE_CLUSTER"] = np.arange(1000, 1000 + n)
    amico["CROSS_ID_CLUSTER"] = np.nan
    amico["RIGHT_ASCENSION_CLUSTER"] = np.asarray(ras) + 0.01
    amico["DECLINATION_CLUSTER"] = dec
    amico["SNR_CLUSTER"] = 5.0
    pzwav = np.zeros(n, dtype=DTYPE)
    pzwav["ID_UNIQUE_CLUSTER"] = np.arange(n)
    pzwav["CROSS_ID_CLUSTER"] = amico["ID_UNIQUE_CLUSTER"]
    pzwav["RIGHT_ASCENSION_CLUSTER"] = ras
    pzwav["DECLINATION_CLUSTER"] = dec
    pzwav["SNR_CLUSTER"] = 6.0
    return pzwav, amico


def _xs(trace):
    x = np.asarray(trace.x, dtype=float)
    return x[np.isfinite(x)]


def _oval_count(trace):
    # One closed outline per pair, separated by NaN gaps
    if trace is None:
        return 0
    x = np.asarray(trace.x, dtype=float)
    gaps = np.isnan(x)
    return int(np.sum(gaps & ~np.roll(gaps, 1))) + (0 if gaps[-1] else 1)


class MatchedOvalsTest(unittest.TestCase):
    def test_ovals_not_cut_by_a_stale_relayout_view(self):
        pzwav, amico = _pairs([10.0, 20.0, 30.0])
        # The last relayout event points somewhere else (a pan since, or a partial event)
        stale = {"xaxis.range[0]": 100.0, "xaxis.range[1]": 101.0,
                 "yaxis.range[0]": 0.0, "yaxis.range[1]": 1.0}
        trace = TraceCreator()._matched_pair_trace(pzwav, amico, stale)
        self.assertIsNotNone(trace)
        self.assertEqual(trace.name, "Matched Pair")
        self.assertEqual(_oval_count(trace), 3)

    def test_ovals_follow_the_culled_rows(self):
        """A viewport patch builds ovals from the rows of the new window only."""
        pzwav, amico = _pairs([10.0, 20.0, 30.0])
        moved = TraceCreator()._matched_pair_trace(pzwav[2:], amico, None)
        self.assertEqual(_oval_count(moved), 1)
        self.assertGreater(_xs(moved).min(), 29.9)


class MatchingHintTest(unittest.TestCase):
    def test_layout_hint_needs_both_catalogs(self):
        section = SidebarSections.create_cluster_matching_section()
        found = {}

        def walk(node):
            if node is None or isinstance(node, (str, int, float)):
                return
            if isinstance(node, (list, tuple)):
                for child in node:
                    walk(child)
                return
            if getattr(node, "id", None):
                found[node.id] = node
            walk(getattr(node, "children", None))

        walk(section)
        self.assertIn("matching-clusters-help", found)
        self.assertNotIn("viewport-zoom-indicator", found)
        self.assertEqual(found["matching-clusters-help"].children, MATCHING_NEEDS_BOTH_HINT)
        self.assertIn("both catalogs", MATCHING_NEEDS_BOTH_HINT)
        self.assertTrue(found["matching-clusters-switch"].disabled)

    def test_hint_follows_algorithm(self):
        from cluster_visualization.callbacks import ui_callbacks as uc

        callbacks = {}

        class App:
            def callback(self, *a, **k):
                def deco(func):
                    callbacks[func.__name__] = func
                    return func
                return deco

            def clientside_callback(self, *a, **k):
                pass

        with mock.patch.object(uc.UICallbacks, "setup_callbacks", lambda self: None):
            ui = uc.UICallbacks(App())
        ui._setup_button_state_callbacks()
        toggle = callbacks["toggle_matching_clusters_switch"]
        self.assertEqual(toggle("PZWAV"), (True, MATCHING_NEEDS_BOTH_HINT))
        self.assertEqual(toggle("AMICO"), (True, MATCHING_NEEDS_BOTH_HINT))
        self.assertEqual(toggle("BOTH"), (False, MATCHING_READY_HINT))


if __name__ == "__main__":
    unittest.main()
