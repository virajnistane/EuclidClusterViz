"""
Browse mode, server side (callbacks/browse_callbacks.py and the browse-focus-store path
of ClusterModalCallbacks.select_browsed_cluster).

- Sorting: missing values last in both directions, ties keep catalog order, strings sort
  as strings, "#" is the catalog order.
- The cursor: steps are clamped, a clicked cell maps to its global position, a sort
  change follows the cursor's cluster, a page change moves nothing.
- No render / switch off, catalog-dependent columns, DET names, the filtered-row cache.
- MainPlotCallbacks.effective_filter_values matches the override block it replaced.
- Tags: the Tag column, the row colours, staying on the page while tagging, and the CSV
  export of every listed cluster.
- A browse focus selects the cluster by ID and opens the cluster tab.
"""

import io
import math
import unittest
from types import SimpleNamespace
from unittest import mock

import dash
import numpy as np
import pandas as pd
from dash import no_update

from cluster_visualization.callbacks import browse_callbacks as bc
from cluster_visualization.callbacks import cluster_modal_callbacks as cmc
from cluster_visualization.callbacks.browse_callbacks import BrowseCallbacks
from cluster_visualization.callbacks.cluster_modal_callbacks import ClusterModalCallbacks
from cluster_visualization.callbacks.main_plot import (
    FILTER_KEYS,
    MATCHING_KEY,
    UPLOAD_CONTENTS_KEY,
    UPLOAD_FILENAME_KEY,
    MainPlotCallbacks,
    applied_fingerprint,
)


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


DTYPE = [
    ("ID_UNIQUE_CLUSTER", "i8"),
    ("RIGHT_ASCENSION_CLUSTER", "f8"),
    ("DECLINATION_CLUSTER", "f8"),
    ("Z_CLUSTER", "f8"),
    ("SNR_CLUSTER", "f8"),
    ("DET_CODE_NB", "i4"),
]
BASE_ID = 2**40


def _catalog(n=12):
    arr = np.zeros(n, dtype=DTYPE)
    arr["ID_UNIQUE_CLUSTER"] = BASE_ID + np.arange(n)
    arr["RIGHT_ASCENSION_CLUSTER"] = 50.0 + np.arange(n) * 0.123456789
    arr["DECLINATION_CLUSTER"] = -40.0 - np.arange(n) * 0.1
    arr["Z_CLUSTER"] = np.linspace(0.1, 1.2, n)
    # SNR: distinct except a tie (rows 1 and 4) and one missing (row 6)
    snr = np.array([5.0, 9.0, 3.0, 7.0, 9.0, 4.0, np.nan, 8.0, 6.0, 2.0, 10.0, 1.0])[:n]
    arr["SNR_CLUSTER"] = snr
    arr["DET_CODE_NB"] = [2, 1] * (n // 2) + [2] * (n % 2)
    return arr


class _FakeLoader:
    def __init__(self, merged):
        self.data = {"algorithm": "PZWAV", "data_detcluster_mergedcat": merged}

    def load_data(self, algorithm):
        return self.data


class _FakeTraceCreator:
    def __init__(self):
        self.calls = []

    def selected_clusters(self, data, **kw):
        self.calls.append(kw)
        merged = data["data_detcluster_mergedcat"]
        lower = kw.get("snr_threshold_lower_pzwav")
        if lower is not None:
            merged = merged[~(merged["SNR_CLUSTER"] < lower)]
        return merged


APPLIED = {
    "snr-range-slider-pzwav": [0, 100],
    "snr-range-slider-amico": [0, 100],
    "snr-include-missing-pzwav": True,
    "snr-include-missing-amico": True,
    "redshift-range-slider": [0, 3],
    "redshift-include-missing": True,
    "richness-mode-radio": "none",
    "richness-range-slider-zp": [0, 200],
    "richness-include-missing-zp": True,
    "flag-quality-zp-checklist": [],
    "richness-range-slider-rs": [0, 200],
    "richness-include-missing-rs": True,
    "flag-quality-rs-checklist": [],
    "catalog-filter-dropdown": [],
    "catalog-filter-mode": "with",
    "matching-clusters-switch": False,
    "idcluster-upload": None,
}


class BrowseHelpersTest(unittest.TestCase):
    def test_nans_last_both_directions_and_stable_ties(self):
        values = np.array([3.0, np.nan, 1.0, 3.0, np.nan, 2.0])
        self.assertEqual(BrowseCallbacks._sort_order(values, False).tolist(), [2, 5, 0, 3, 1, 4])
        self.assertEqual(BrowseCallbacks._sort_order(values, True).tolist(), [0, 3, 5, 2, 1, 4])

    def test_strings_sort_as_strings_missing_last(self):
        values = np.array(["b", "—", "a", "b", "AMICO"], dtype=object)
        self.assertEqual(BrowseCallbacks._sort_order(values, False).tolist(), [4, 2, 0, 3, 1])
        self.assertEqual(BrowseCallbacks._sort_order(values, True).tolist(), [0, 3, 2, 4, 1])

    def test_large_int_ids_sort_exactly(self):
        values = np.array([BASE_ID + 3, BASE_ID + 1, BASE_ID + 2], dtype=np.int64)
        self.assertEqual(BrowseCallbacks._sort_order(values, True).tolist(), [0, 2, 1])

    def test_step_is_clamped(self):
        step = BrowseCallbacks._step_index
        self.assertEqual(step(None, 1, 5), 0)
        self.assertEqual(step(None, -1, 5), 0)
        self.assertEqual(step(0, -1, 5), 0)
        self.assertEqual(step(4, 1, 5), 4)
        self.assertEqual(step(2, 1, 5), 3)
        self.assertIsNone(step(None, 1, 0))

    def test_det_names(self):
        labels = BrowseCallbacks._det_labels(np.array([2.0, 1.0, 3.0, np.nan]))
        self.assertEqual(labels.tolist(), ["PZWAV", "AMICO", "3", "—"])
        self.assertEqual(BrowseCallbacks._det_labels(np.array([2, 1, 0])).tolist(), ["PZWAV", "AMICO", "0"])

    def test_row_format(self):
        table = BrowseCallbacks._build_table(_catalog())
        row = BrowseCallbacks._format_row(table, 6, 3)
        self.assertEqual(row["id"], BASE_ID + 6)
        self.assertIsInstance(row["id"], int)
        self.assertEqual(row["ID_UNIQUE_CLUSTER"], BASE_ID + 6)
        self.assertEqual(row["#"], 3)
        self.assertEqual(row["RA"], f"{50.0 + 6 * 0.123456789:.5f}")
        self.assertEqual(row["SNR_CLUSTER"], "—")
        self.assertEqual(row["DET"], "PZWAV")

    def test_columns_limited_to_catalog_fields(self):
        table = BrowseCallbacks._build_table(_catalog())
        ids = [c["id"] for c in BrowseCallbacks._columns_for(table)]
        self.assertEqual(ids, ["#", "ID_UNIQUE_CLUSTER", "TAG", "RA", "DEC", "Z_CLUSTER", "SNR_CLUSTER", "DET"])

    def test_position_column_is_catalog_order(self):
        table = BrowseCallbacks._build_table(_catalog())
        for descending in (False, True):
            order = BrowseCallbacks._order(table, "#", descending)
            self.assertEqual(order.tolist(), list(range(12)))


class BrowseCallbackTest(unittest.TestCase):
    PAGE = 5

    def setUp(self):
        self.merged = _catalog()
        self.tc = _FakeTraceCreator()
        self.cb = BrowseCallbacks(_CollectingApp(), _FakeLoader(self.merged), self.tc)
        self.fn = self.cb.app.callbacks["update_browse_table"]
        # SNR descending: 10, 9 (row 1), 9 (row 4), 8, 7, 6, 5, 4, 3, 2, 1, NaN
        self.snr_desc = [10, 1, 4, 7, 3, 8, 0, 5, 2, 9, 11, 6]

    def call(self, trigger, **kw):
        args = dict(
            enabled=True,
            meta={"algorithm": "PZWAV", "rendered_at": 1.0},
            sort_by=[{"column_id": "SNR_CLUSTER", "direction": "desc"}],
            page_current=0,
            active_cell=None,
            prev=None,
            next=None,
            key=None,
            applied=dict(APPLIED),
            selection=None,
            tagged=[],
            algorithm="PZWAV",
            state=None,
            page_size=self.PAGE,
            matching=False,
            selected=None,
        )
        args.update(kw)
        triggers = [trigger] if isinstance(trigger, str) else trigger
        ctx = SimpleNamespace(triggered=[{"prop_id": t, "value": None} for t in triggers])
        with mock.patch.object(bc, "callback_context", ctx):
            out = self.fn(
                args["enabled"], args["meta"], args["sort_by"], args["page_current"],
                args["active_cell"], args["prev"], args["next"], args["key"], args["applied"],
                args["selection"], args["tagged"], args["algorithm"], args["state"], args["page_size"], args["matching"],
                args["selected"],
                *([None] * len(FILTER_KEYS)),
            )
        names = ["data", "columns", "page_count", "page", "style", "active_cell", "summary", "state", "focus"]
        return dict(zip(names, out))

    def ids(self, rows):
        return [BASE_ID + r for r in rows]

    def test_switch_off_is_no_update(self):
        out = self.call("browse-mode-switch.value", enabled=False)
        self.assertTrue(all(v is no_update for v in out.values()))

    def test_no_render_shows_message(self):
        out = self.call("browse-mode-switch.value", meta=None)
        self.assertEqual(out["data"], [])
        self.assertEqual(out["summary"], bc.NOT_RENDERED)
        self.assertIsNone(out["state"])
        self.assertIs(out["focus"], no_update)

    def test_switch_on_selects_and_zooms_to_first_row(self):
        first = BASE_ID + self.snr_desc[0]
        out = self.call("browse-mode-switch.value", sort_by=[], state={"index": 7, "id": BASE_ID + self.snr_desc[7]})
        self.assertEqual([r["id"] for r in out["data"]], self.ids(self.snr_desc[:5]))
        self.assertEqual([r["#"] for r in out["data"]], [1, 2, 3, 4, 5])
        self.assertEqual(out["page_count"], 3)
        self.assertEqual(out["page"], 0)
        self.assertEqual(out["state"]["index"], 0)
        self.assertEqual(out["state"]["id"], first)
        self.assertEqual(out["focus"]["id"], first)
        self.assertIn("ts", out["focus"])
        self.assertEqual(out["style"][0]["if"], {"row_index": 0})
        self.assertEqual(out["summary"], "12 clusters · sorted by SNR_CLUSTER ↓ · 1 / 12")

    def test_switch_on_keeps_the_selected_cluster(self):
        target = self.snr_desc[7]
        record = {
            "ID_UNIQUE_CLUSTER": BASE_ID + target,
            "RIGHT_ASCENSION_CLUSTER": float(self.merged["RIGHT_ASCENSION_CLUSTER"][target]),
            "DECLINATION_CLUSTER": float(self.merged["DECLINATION_CLUSTER"][target]),
        }
        out = self.call("browse-mode-switch.value", selected=record)
        self.assertEqual((out["page"], out["state"]["id"]), (1, BASE_ID + target))
        self.assertEqual(out["style"][0]["if"], {"row_index": 2})
        self.assertIs(out["focus"], no_update)

        # Not listed, or the same ID in another catalog: no row, but not deselected either
        for other in (
            dict(record, ID_UNIQUE_CLUSTER=BASE_ID + 999),
            dict(record, DECLINATION_CLUSTER=12.0),
        ):
            out = self.call("browse-mode-switch.value", selected=other)
            self.assertEqual((out["page"], out["state"], out["style"]), (0, None, []))
            self.assertEqual(len(out["data"]), 5)
            self.assertIs(out["focus"], no_update)

    def test_active_cell_selects_global_index(self):
        target = self.snr_desc[7]
        cell = {"row": 2, "column": 1, "column_id": "ID_UNIQUE_CLUSTER", "row_id": BASE_ID + target}
        out = self.call("browse-table.active_cell", active_cell=cell, page_current=1)
        self.assertEqual(out["state"]["index"], 7)
        self.assertEqual(out["state"]["id"], BASE_ID + target)
        self.assertEqual(out["focus"]["id"], BASE_ID + target)
        self.assertAlmostEqual(out["focus"]["ra"], float(self.merged["RIGHT_ASCENSION_CLUSTER"][target]))
        self.assertIn("ts", out["focus"])
        self.assertEqual(out["page"], 1)
        self.assertIs(out["active_cell"], no_update)
        self.assertEqual(out["summary"], "12 clusters · sorted by SNR_CLUSTER ↓ · 8 / 12")
        self.assertEqual(out["style"][0]["if"], {"row_index": 2})

    def test_active_cell_without_row_id_uses_page_offset(self):
        out = self.call("browse-table.active_cell", active_cell={"row": 1, "column": 0}, page_current=2)
        self.assertEqual(out["state"]["index"], 11)

    def test_cleared_active_cell_is_no_update(self):
        out = self.call("browse-table.active_cell", active_cell=None)
        self.assertTrue(all(v is no_update for v in out.values()))

    def test_steps_clamp_and_page_follows(self):
        out = self.call("browse-next-btn.n_clicks", next=1)
        self.assertEqual(out["state"]["index"], 0)
        self.assertEqual(out["focus"]["id"], BASE_ID + self.snr_desc[0])
        self.assertIsNone(out["active_cell"])

        out = self.call("browse-prev-btn.n_clicks", prev=1, state=out["state"])
        self.assertEqual(out["state"]["index"], 0)

        last = {"index": 11, "id": BASE_ID + self.snr_desc[11]}
        out = self.call("browse-key-store.data", key={"delta": 1, "ts": 1}, state=last)
        self.assertEqual(out["state"]["index"], 11)
        self.assertEqual(out["page"], 2)

        at4 = {"index": 4, "id": BASE_ID + self.snr_desc[4]}
        out = self.call("browse-key-store.data", key={"delta": 1, "ts": 2}, state=at4)
        self.assertEqual(out["state"]["index"], 5)
        self.assertEqual(out["page"], 1)
        self.assertEqual(out["focus"]["id"], BASE_ID + self.snr_desc[5])

    def test_sort_change_keeps_cursor_and_moves_page(self):
        cursor = {"index": 0, "id": BASE_ID + 10}  # top SNR, row 10
        asc = [{"column_id": "SNR_CLUSTER", "direction": "asc"}]
        out = self.call("browse-table.sort_by", sort_by=asc, state=cursor)
        # Ascending: 1, 2, 3, 4, 5, 6, 7, 8, 9, 9, 10, NaN -> row 10 at position 10
        self.assertEqual(out["state"]["index"], 10)
        self.assertEqual(out["state"]["id"], BASE_ID + 10)
        self.assertEqual(out["page"], 2)
        self.assertIs(out["focus"], no_update)

    def test_page_change_moves_nothing(self):
        cursor = {"index": 0, "id": BASE_ID + 10}
        out = self.call("browse-table.page_current", page_current=1, state=cursor)
        self.assertEqual(out["page"], 1)
        self.assertEqual([r["id"] for r in out["data"]], self.ids(self.snr_desc[5:10]))
        self.assertEqual(out["state"]["index"], 0)
        self.assertIs(out["focus"], no_update)

    def test_page_and_sort_work_when_the_active_cell_is_cleared_too(self):
        """The table clears active_cell on every page or sort change; Dash reports both"""
        cursor = {"index": 0, "id": BASE_ID + 10}
        out = self.call(
            ["browse-table.page_current", "browse-table.active_cell"], page_current=1, state=cursor
        )
        self.assertEqual(out["page"], 1)
        self.assertEqual([r["id"] for r in out["data"]], self.ids(self.snr_desc[5:10]))
        self.assertIs(out["focus"], no_update)

        asc = [{"column_id": "SNR_CLUSTER", "direction": "asc"}]
        out = self.call(
            ["browse-table.sort_by", "browse-table.active_cell"], sort_by=asc, state=cursor
        )
        self.assertEqual((out["page"], out["state"]["index"]), (2, 10))

    def test_cluster_clicked_on_the_plot_is_highlighted(self):
        """Its page opens and its row is the cursor, without zooming the map again"""
        cursor = {"index": 0, "id": BASE_ID + 10}
        target = self.snr_desc[7]
        selection = {"id": BASE_ID + target, "algorithm": "PZWAV", "ts": 1.0}
        out = self.call("plot-selection-store.data", selection=selection, state=cursor)
        self.assertEqual((out["page"], out["state"]["index"]), (1, 7))
        self.assertEqual(out["data"][2]["id"], BASE_ID + target)
        self.assertEqual(out["style"][0]["if"], {"row_index": 2})
        self.assertIsNone(out["active_cell"])
        self.assertIs(out["focus"], no_update)

        for ignored in (
            dict(selection, id=BASE_ID + 999),  # not listed
            dict(selection, algorithm="AMICO"),  # another catalog's ID
            None,
        ):
            out = self.call("plot-selection-store.data", selection=ignored, state=cursor)
            self.assertTrue(all(v is no_update for v in out.values()))
        out = self.call("plot-selection-store.data", selection=selection, enabled=False)
        self.assertTrue(all(v is no_update for v in out.values()))

    def test_render_drops_a_cursor_no_longer_shown(self):
        cursor = {"index": 3, "id": BASE_ID + 999}
        out = self.call("rendered-meta-store.data", state=cursor, page_current=2)
        self.assertIsNone(out["state"])
        self.assertEqual(out["page"], 0)
        self.assertIs(out["focus"], no_update)

    def test_redraw_without_cursor_keeps_page(self):
        out = self.call("rendered-meta-store.data", page_current=2)
        self.assertEqual(out["page"], 2)
        self.assertEqual(out["style"], [])

    def test_highlight_only_on_cursor_page(self):
        self.assertEqual(BrowseCallbacks._highlight(7, 1, 5)[0]["if"], {"row_index": 2})
        self.assertEqual(BrowseCallbacks._highlight(7, 0, 5), [])
        self.assertEqual(BrowseCallbacks._highlight(None, 0, 5), [])

    def tag(self, row, tag, **changes):
        """tagged-clusters-store entry for a catalog row."""
        record = {name: self.merged[name][row].item() for name in self.merged.dtype.names}
        return dict(record, cluster_tag=tag, dataset_label="", **changes)

    def test_tags_fill_the_column_and_colour_the_row(self):
        tagged = [self.tag(1, "good"), self.tag(4, "bad"), self.tag(7, "dubious"), self.tag(9, "good")]
        out = self.call("tagged-clusters-store.data", tagged=tagged)
        self.assertEqual([r["TAG"] for r in out["data"]], ["", "Good", "Bad", "Dubious", ""])
        colours = {s["if"]["row_index"]: s["backgroundColor"] for s in out["style"]}
        self.assertEqual(
            colours, {1: bc.TAG_COLOURS["good"], 2: bc.TAG_COLOURS["bad"], 3: bc.TAG_COLOURS["dubious"]}
        )

    def test_current_row_keeps_its_tag_colour(self):
        state = {"index": 1, "id": BASE_ID + 1}
        style = self.call("tagged-clusters-store.data", state=state, tagged=[self.tag(1, "bad")])["style"]
        self.assertTrue(all(s["if"] == {"row_index": 1} for s in style))
        merged = {k: v for s in style for k, v in s.items()}
        self.assertEqual(merged["backgroundColor"], bc.TAG_COLOURS["bad"])
        self.assertEqual(merged["fontWeight"], "600")
        self.assertIn("--cv-accent", merged["borderTop"])

    def test_same_id_of_another_catalog_is_not_tagged(self):
        """AMICO and PZWAV catalogs can reuse an ID: the sky position must match too"""
        elsewhere = self.tag(1, "good")
        elsewhere["DECLINATION_CLUSTER"] = 12.0
        out = self.call("tagged-clusters-store.data", tagged=[elsewhere])
        self.assertEqual({r["TAG"] for r in out["data"]}, {""})
        self.assertEqual(out["style"], [])

    def test_tagging_stays_on_the_page_and_moves_nothing(self):
        state = {"index": 0, "id": BASE_ID + self.snr_desc[0]}
        out = self.call(
            "tagged-clusters-store.data", page_current=1, state=state, tagged=[self.tag(8, "good")],
            active_cell={"row": 0, "row_id": BASE_ID + 8},
        )
        self.assertEqual(out["page"], 1)
        self.assertEqual(out["state"], state | {"ra": out["state"]["ra"], "dec": out["state"]["dec"]})
        self.assertIs(out["focus"], no_update)
        self.assertIs(out["active_cell"], no_update)  # arrow keys keep working in the table

    def test_sort_by_tag_untagged_last(self):
        by_tag = [{"column_id": "TAG", "direction": "asc"}]
        tagged = [self.tag(2, "good"), self.tag(5, "bad"), self.tag(9, "dubious")]
        out = self.call("browse-table.sort_by", sort_by=by_tag, tagged=tagged)
        self.assertEqual([r["id"] for r in out["data"]], self.ids([5, 9, 2, 0, 1]))
        by_tag[0]["direction"] = "desc"
        out = self.call("browse-table.sort_by", sort_by=by_tag, tagged=tagged)
        self.assertEqual([r["id"] for r in out["data"]], self.ids([2, 9, 5, 0, 1]))
        # Another set of tags is sorted afresh; with no tag at all: catalog order
        out = self.call("browse-table.sort_by", sort_by=by_tag, tagged=[self.tag(6, "bad")])
        self.assertEqual(out["data"][0]["id"], BASE_ID + 6)
        out = self.call("browse-table.sort_by", sort_by=by_tag, tagged=None)
        self.assertEqual([r["id"] for r in out["data"]], self.ids(range(5)))

    def export(self, meta={"algorithm": "PZWAV", "rendered_at": 1.0}, sort_by=None, tagged=None, clicks=1):
        return self.cb.app.callbacks["export_browse_table"](
            clicks, meta, sort_by, dict(APPLIED), tagged, False, *([None] * len(FILTER_KEYS))
        )

    def test_export_holds_every_row_in_table_order(self):
        download, message = self.export(tagged=[self.tag(4, "good")])
        self.assertIs(message, no_update)
        self.assertRegex(download["filename"], r"^clusters_PZWAV_\d{8}_\d{6}\.csv$")
        df = pd.read_csv(io.StringIO(download["content"]), keep_default_na=False)
        self.assertEqual(
            list(df.columns),
            ["ID_UNIQUE_CLUSTER", "cluster_tag", "RIGHT_ASCENSION_CLUSTER", "DECLINATION_CLUSTER",
             "Z_CLUSTER", "SNR_CLUSTER", "DETECTION"],
        )
        self.assertEqual(df["ID_UNIQUE_CLUSTER"].tolist(), self.ids(self.snr_desc))
        self.assertEqual(df["cluster_tag"].tolist(), ["", "", "good"] + [""] * 9)
        # Full catalog precision, not the rounded text of the table; missing values empty
        self.assertEqual(float(df["RIGHT_ASCENSION_CLUSTER"][0]), self.merged["RIGHT_ASCENSION_CLUSTER"][10])
        self.assertEqual(df["SNR_CLUSTER"].iloc[-1], "")

        by_id = [{"column_id": "ID_UNIQUE_CLUSTER", "direction": "asc"}]
        df = pd.read_csv(io.StringIO(self.export(sort_by=by_id)[0]["content"]))
        self.assertEqual(df["ID_UNIQUE_CLUSTER"].tolist(), self.ids(range(12)))

    def test_export_without_a_render_says_so(self):
        self.assertEqual(self.export(meta=None), (no_update, bc.NOT_RENDERED))
        self.assertEqual(self.export(clicks=0), (no_update, no_update))

    def test_rows_are_cached_across_pages_and_steps(self):
        self.call("browse-mode-switch.value")
        self.call("browse-table.page_current", page_current=1)
        self.call("browse-next-btn.n_clicks", next=1)
        self.assertEqual(len(self.tc.calls), 1)
        # A redraw with the same filters reuses the rows; new filters refilter
        self.call("rendered-meta-store.data", meta={"algorithm": "PZWAV", "rendered_at": 2.0})
        self.assertEqual(len(self.tc.calls), 1)
        self.call("applied-filters-store.data", applied=dict(APPLIED, **{"snr-range-slider-pzwav": [5, 100]}))
        self.assertEqual(len(self.tc.calls), 2)

    def test_applied_filters_are_used(self):
        applied = dict(APPLIED, **{"snr-range-slider-pzwav": [5, 100]})
        out = self.call("applied-filters-store.data", applied=applied)
        self.assertEqual(self.tc.calls[-1]["snr_threshold_lower_pzwav"], 5)
        # 10, 9, 9, 8, 7, 6, 5 and the missing SNR (kept by the fake filter)
        self.assertTrue(out["summary"].startswith("8 clusters"))

    def test_ranges_dropped_after_algorithm_switch(self):
        applied = dict(APPLIED, **{"snr-range-slider-pzwav": [5, 100]})
        meta = {"algorithm": "PZWAV", "ranges_dropped_for": applied_fingerprint(applied)}
        self.call("rendered-meta-store.data", applied=applied, meta=meta)
        self.assertIsNone(self.tc.calls[-1]["snr_threshold_lower_pzwav"])
        self.assertIsNone(self.tc.calls[-1]["z_threshold_lower"])
        # A later Apply (new snapshot) uses its ranges again
        applied2 = dict(applied, **{"snr-range-slider-pzwav": [6, 100]})
        self.call("applied-filters-store.data", applied=applied2, meta=meta)
        self.assertEqual(self.tc.calls[-1]["snr_threshold_lower_pzwav"], 6)


class EffectiveFilterValuesTest(unittest.TestCase):
    """effective_filter_values reproduces update_plot_options' former inline overrides."""

    @staticmethod
    def _old_override(applied_filters, live):
        # The block update_plot_options had before the helper
        v = dict(live)
        if applied_filters:
            for key in [
                "matching-clusters-switch", "snr-range-slider-pzwav", "snr-range-slider-amico",
                "redshift-range-slider", "richness-range-slider-zp", "richness-range-slider-rs",
                "flag-quality-zp-checklist", "flag-quality-rs-checklist", "richness-mode-radio",
                "snr-include-missing-pzwav", "snr-include-missing-amico", "redshift-include-missing",
                "richness-include-missing-zp", "richness-include-missing-rs",
                "catalog-filter-dropdown", "catalog-filter-mode",
            ]:
                v[key] = applied_filters.get(key, v[key])
            if applied_filters.get("idcluster-upload") is None:
                v[UPLOAD_CONTENTS_KEY] = None
        return v

    def live(self):
        live = {key: f"live:{key}" for key in FILTER_KEYS}
        live[MATCHING_KEY] = True
        return live

    def test_matches_old_block(self):
        partial = {k: v for k, v in APPLIED.items() if k not in ("redshift-range-slider", "catalog-filter-mode")}
        cases = [
            None,
            {},
            dict(APPLIED),
            partial,
            dict(APPLIED, **{"idcluster-upload": "ids.csv:120"}),
        ]
        for applied in cases:
            with self.subTest(applied=applied):
                self.assertEqual(
                    MainPlotCallbacks.effective_filter_values(applied, self.live()),
                    self._old_override(applied, self.live()),
                )

    def test_upload_kept_only_when_applied(self):
        values = MainPlotCallbacks.effective_filter_values(dict(APPLIED), self.live())
        self.assertIsNone(values[UPLOAD_CONTENTS_KEY])
        self.assertEqual(values[UPLOAD_FILENAME_KEY], f"live:{UPLOAD_FILENAME_KEY}")
        values = MainPlotCallbacks.effective_filter_values(
            dict(APPLIED, **{"idcluster-upload": "ids.csv:120"}), self.live()
        )
        self.assertEqual(values[UPLOAD_CONTENTS_KEY], f"live:{UPLOAD_CONTENTS_KEY}")

    def test_kwargs_match_resolve_filter_kwargs(self):
        values = MainPlotCallbacks.effective_filter_values(dict(APPLIED), self.live())
        kw = MainPlotCallbacks.filter_kwargs_from_values(values)
        expected = MainPlotCallbacks._resolve_filter_kwargs(
            [0, 100], [0, 100], True, True, [0, 3], True, [0, 200], [0, 200], True, True,
            "none", [], [], None, f"live:{UPLOAD_FILENAME_KEY}",
            catalog_filter_ids=[], catalog_filter_mode="with",
        )
        self.assertEqual(kw, expected)
        self.assertEqual(kw["snr_threshold_lower_pzwav"], 0)
        dropped = MainPlotCallbacks.filter_kwargs_from_values(values, drop_ranges=True)
        self.assertIsNone(dropped["snr_threshold_lower_pzwav"])
        self.assertIsNone(dropped["z_threshold_upper"])
        self.assertTrue(dropped["z_include_missing"])

    def test_fingerprint_is_order_independent(self):
        a = {"x": [1, 2], "y": None}
        b = {"y": None, "x": [1, 2]}
        self.assertEqual(applied_fingerprint(a), applied_fingerprint(b))
        self.assertNotEqual(applied_fingerprint(a), applied_fingerprint({"x": [1, 3], "y": None}))


class BrowseSelectionTest(unittest.TestCase):
    RECORD = {"ID_UNIQUE_CLUSTER": BASE_ID + 5, "SNR_CLUSTER": 7.5, "Z_CLUSTER": 0.42}

    def setUp(self):
        self.cb = ClusterModalCallbacks.__new__(ClusterModalCallbacks)
        self.cb.app = _CollectingApp()
        self.cb.selected_cluster = None
        self.resolved = []

        def resolve(point, algorithm):
            self.resolved.append((point, algorithm))
            row = point.get("customdata") or []
            found = len(row) > 3 and row[3] == self.RECORD["ID_UNIQUE_CLUSTER"]
            return (dict(self.RECORD) if found else None), "test"

        self.cb._resolve_merged_record_for_click = resolve
        self.cb._tile_for_cluster = lambda algorithm, cluster_id: "102018"
        self.cb._build_cluster_tab_content = lambda *a, **k: ("card", a, k)
        self.cb._setup_cluster_click_callback()
        self.click = self.cb.app.callbacks["handle_cluster_click"]
        self.browse = self.cb.app.callbacks["select_browsed_cluster"]

    def fire(self, prop_id, click=None, aladin=None, figure=None):
        ctx = SimpleNamespace(triggered=[{"prop_id": prop_id, "value": None}])
        with mock.patch.object(cmc, "callback_context", ctx):
            return self.click(click, aladin, "PZWAV", figure)

    def test_browse_focus_resolves_by_id_and_opens_cluster_tab(self):
        focus = {"id": BASE_ID + 5, "ra": 54.2, "dec": -50.1, "ts": 1.0}
        no_sel, content_style, card, tab, record, box = self.browse(focus, "PZWAV")
        point, algorithm = self.resolved[-1]
        self.assertEqual(point["customdata"], [None, None, None, BASE_ID + 5])
        self.assertEqual((point["x"], point["y"]), (54.2, -50.1))
        self.assertEqual(algorithm, "PZWAV")
        self.assertEqual(no_sel, {"display": "none"})
        self.assertEqual(content_style, {"display": "block"})
        self.assertEqual(tab, "cluster-tab")
        self.assertEqual(record["ID_UNIQUE_CLUSTER"], BASE_ID + 5)
        self.assertEqual(box, {"ra": 54.2, "dec": -50.1})
        self.assertEqual(card[2]["tile"], "102018")
        self.assertEqual(self.cb.selected_cluster["trace_name"], "Browse")

    def test_empty_focus_changes_nothing(self):
        out = self.browse(None, "PZWAV")
        self.assertTrue(all(v is no_update for v in out))

    def test_aladin_path_unchanged(self):
        aladin = {"ra": 54.2, "dec": -50.1, "name": BASE_ID + 5}
        out = self.fire("aladin-click-store.data", aladin=aladin)
        self.assertEqual(out[3], "cluster-tab")
        self.assertEqual(self.cb.selected_cluster["trace_name"], "Aladin")
        self.assertEqual((out[6]["id"], out[6]["algorithm"]), (BASE_ID + 5, "PZWAV"))

    def test_plot_click_reports_the_cluster_to_browse_mode(self):
        figure = {"data": [{"name": "Merged PZWAV (3 clusters)", "x": [54.2], "y": [-50.1]}]}

        def click(cluster_id):
            point = {"curveNumber": 0, "x": 54.2, "y": -50.1, "customdata": cluster_id}
            return self.fire("cluster-plot.clickData", click={"points": [point]}, figure=figure)

        out = click(BASE_ID + 5)
        self.assertEqual(out[4]["ID_UNIQUE_CLUSTER"], BASE_ID + 5)
        self.assertEqual((out[6]["id"], out[6]["algorithm"]), (BASE_ID + 5, "PZWAV"))
        self.assertIs(click(1)[6], no_update)  # no catalogue record: the table stays

    def test_no_dependency_cycle(self):
        """Table -> selection and selection -> table must not form a loop (Dash rejects it)"""
        app = dash.Dash(__name__)
        BrowseCallbacks(app, None, None)
        modal = ClusterModalCallbacks.__new__(ClusterModalCallbacks)
        modal.app = app
        modal.setup_callbacks()
        edges = {}
        for output, spec in app.callback_map.items():
            outs = {o.split("@")[0] for o in output.strip(".").split("...")}
            for i in spec["inputs"]:
                prop = f"{i['id']}.{i['property']}"
                # A callback may list its own output as input
                edges.setdefault(prop, set()).update(outs if prop not in outs else ())
        reached, todo = set(), ["plot-selection-store.data"]
        while todo:
            for prop in edges.get(todo.pop(), ()):
                if prop not in reached:
                    reached.add(prop)
                    todo.append(prop)
        self.assertIn("browse-focus-store.data", reached)
        self.assertNotIn("plot-selection-store.data", reached)


if __name__ == "__main__":
    unittest.main()
