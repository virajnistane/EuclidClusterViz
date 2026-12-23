"""
Browse mode: every cluster passing the applied filters, whole sky, in a sorted and
paged table below the map.

The table pages and sorts on the server (DataTable sort_action / page_action "custom"),
so only one page of rows is ever sent. Picking a row, Prev / Next or a key step moves a
cursor (browse-state-store) and writes browse-focus-store; the browser zooms the map on
it and ClusterModalCallbacks selects the cluster as a left click would. The other way
round, a cluster clicked on the map or in Aladin (plot-selection-store) moves the cursor
to its row without zooming.

Tagged clusters (tagged-clusters-store) show their tag in a column and as the row colour.
"Export CSV" downloads every listed row, not only the page shown.

The filtered rows come from TraceCreator.selected_clusters with the filter values of the
last Render / Apply (MainPlotCallbacks.effective_filter_values), the same rows the map and
the globe draw. They are kept in a small cache, so paging and stepping never refilter.
"""

import hashlib
import json
import math
import threading
import time
from collections import OrderedDict

import numpy as np
import pandas as pd
from dash import Input, Output, State, callback_context, dcc, no_update
from loguru import logger

from cluster_visualization.callbacks.main_plot import (
    FILTER_KEYS,
    FILTER_STATES,
    MATCHING_KEY,
    UPLOAD_CONTENTS_KEY,
    UPLOAD_FILENAME_KEY,
    MainPlotCallbacks,
    applied_fingerprint,
)

MISSING = "—"
POSITION_COLUMN = "#"
DEFAULT_SORT = ("SNR_CLUSTER", True)
DEFAULT_PAGE_SIZE = 15
CACHE_SIZE = 4
NOT_RENDERED = "Render the map to browse clusters"
DET_NAMES = {2: "PZWAV", 1: "AMICO"}
HIGHLIGHT_STYLE = {
    "backgroundColor": "var(--cv-accent-soft, rgba(80, 140, 255, 0.25))",
    "fontWeight": "600",
}
# Current row when it is tagged: the tag keeps the background, the accent goes to the edges
TAGGED_HIGHLIGHT_STYLE = {
    "borderTop": "2px solid var(--cv-accent, #2b5797)",
    "borderBottom": "2px solid var(--cv-accent, #2b5797)",
    "fontWeight": "600",
}

TAG_COLUMN = "TAG"
# Row tints in the colours of the quick-tag buttons
TAG_COLOURS = {
    "good": "rgba(25, 135, 84, 0.20)",
    "bad": "rgba(220, 53, 69, 0.20)",
    "dubious": "rgba(255, 193, 7, 0.28)",
}

# (column id, header, catalog field, format): format is decimals, "int" or "det".
# Only the columns whose field is in the catalog are shown.
COLUMNS = (
    ("ID_UNIQUE_CLUSTER", "ID", "ID_UNIQUE_CLUSTER", "int"),
    ("CROSS_ID_CLUSTER", "Cross ID", "CROSS_ID_CLUSTER", "int"),
    ("RA", "RA", "RIGHT_ASCENSION_CLUSTER", 5),
    ("DEC", "Dec", "DECLINATION_CLUSTER", 5),
    ("Z_CLUSTER", "z", "Z_CLUSTER", 3),
    ("SNR_CLUSTER", "SNR", "SNR_CLUSTER", 1),
    ("RICHNESS_ZP", "Richness ZP", "RICHNESS_ZP", 1),
    ("RICHNESS_RS", "Richness RS", "RICHNESS_RS", 1),
    ("DET", "Det", "DET_CODE_NB", "det"),
)
# CSV headers are the catalog's names; DET is exported as the algorithm name, not the code
EXPORT_HEADERS = {
    col_id: "DETECTION" if fmt == "det" else field for col_id, _header, field, fmt in COLUMNS
}
_FORMATS = {col_id: fmt for col_id, _header, _field, fmt in COLUMNS}

# Outputs of update_browse_table, in order
N_OUTPUTS = 9


class BrowseCallbacks:
    """Server side of browse mode: the cluster table and its cursor."""

    def __init__(self, app, data_loader, trace_creator):
        self.app = app
        self.data_loader = data_loader
        self.trace_creator = trace_creator
        self._cache = OrderedDict()
        self._cache_lock = threading.Lock()
        self.setup_callbacks()

    def setup_callbacks(self):
        self._setup_browse_table_callback()
        self._setup_browse_export_callback()

    # ------------------------------------------------------------------
    # Pure helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _sort_order(values, descending=False):
        """Row order sorting ``values``; ties keep catalog order, missing values last.

        Numbers sort numerically, anything else as strings. Missing (NaN, None or "—")
        rows come last in catalog order whichever the direction.
        """
        values = np.asarray(values)
        n = len(values)
        if n == 0:
            return np.zeros(0, dtype=np.intp)
        if values.dtype.kind in "iub":
            missing = np.zeros(n, dtype=bool)
            keys = values
        elif values.dtype.kind == "f":
            missing = np.isnan(values)
            keys = values
        else:
            missing = np.array(
                [v is None or v == MISSING or (isinstance(v, float) and math.isnan(v)) for v in values],
                dtype=bool,
            )
            keys = values.astype(str)
        present = np.flatnonzero(~missing)
        # Ranks: one integer per distinct value, so descending order stays stable too
        _, ranks = np.unique(keys[present], return_inverse=True)
        ranks = np.asarray(ranks).reshape(-1).astype(np.int64)
        order = present[np.argsort(-ranks if descending else ranks, kind="stable")]
        return np.concatenate([order, np.flatnonzero(missing)]).astype(np.intp)

    @staticmethod
    def _step_index(index, delta, n):
        """Cursor after a step of ``delta``, kept within [0, n - 1]; no cursor starts at 0."""
        if n <= 0:
            return None
        if index is None:
            return 0
        return int(min(max(int(index) + int(delta), 0), n - 1))

    @staticmethod
    def _page_count(n, page_size):
        return max(1, int(math.ceil(n / page_size))) if page_size > 0 else 1

    @staticmethod
    def _det_labels(codes):
        """DET_CODE_NB as algorithm names (2 PZWAV, 1 AMICO, any other code as text)."""
        codes = np.asarray(codes)
        labels = np.empty(len(codes), dtype=object)
        for i, code in enumerate(codes.tolist()):
            if code is None or (isinstance(code, float) and math.isnan(code)):
                labels[i] = MISSING
            elif code in DET_NAMES:
                labels[i] = DET_NAMES[code]
            else:
                labels[i] = str(int(code)) if isinstance(code, float) and code.is_integer() else str(code)
        return labels

    @staticmethod
    def _format_value(value, fmt):
        """Table text for one value; missing / NaN as "—"."""
        if fmt == "det":
            return value
        if value is None:
            return MISSING
        try:
            number = float(value)
        except (TypeError, ValueError):
            return str(value)
        if not math.isfinite(number):
            return MISSING
        if fmt == "int":
            return int(value)
        return f"{number:.{fmt}f}"

    @staticmethod
    def _build_table(subset):
        """Column arrays of the filtered clusters, as the table reads them."""
        names = subset.dtype.names or ()
        if "ID_UNIQUE_CLUSTER" not in names:
            raise ValueError("catalog has no ID_UNIQUE_CLUSTER column")
        cols = {}
        for col_id, _header, field, fmt in COLUMNS:
            if field not in names:
                continue
            raw = np.asarray(subset[field])
            cols[col_id] = BrowseCallbacks._det_labels(raw) if fmt == "det" else raw
        n = len(subset)

        def floats(field):
            if field in names:
                return np.asarray(subset[field], dtype=float)
            return np.full(n, np.nan)

        return {
            "n": n,
            "ids": np.asarray(subset["ID_UNIQUE_CLUSTER"]),
            "ra": floats("RIGHT_ASCENSION_CLUSTER"),
            "dec": floats("DECLINATION_CLUSTER"),
            "cols": cols,
            "orders": {},
        }

    @staticmethod
    def _columns_for(table):
        """DataTable columns: the position, then the catalog's browse columns, with the
        tag next to the ID."""
        columns = [{"name": POSITION_COLUMN, "id": POSITION_COLUMN}]
        for col_id, header, _field, _fmt in COLUMNS:
            if col_id in table["cols"]:
                columns.append({"name": header, "id": col_id})
            if col_id == "ID_UNIQUE_CLUSTER":
                columns.append({"name": "Tag", "id": TAG_COLUMN})
        return columns

    @staticmethod
    def _resolve_sort(sort_by, table):
        """(column, descending) from DataTable sort_by; SNR descending by default."""
        if sort_by:
            first = sort_by[0] or {}
            column = first.get("column_id")
            if column in (POSITION_COLUMN, TAG_COLUMN) or column in table["cols"]:
                return column, first.get("direction") == "desc"
        column, descending = DEFAULT_SORT
        if column in table["cols"]:
            return column, descending
        return POSITION_COLUMN, False

    @classmethod
    def _order(cls, table, column, descending, tags=None):
        """Row order for a sort, cached on the table. "#" is the catalog order.

        The tag order depends on ``tags`` (see _tags_by_row), so it is not cached.
        """
        if column == TAG_COLUMN:
            values = np.full(table["n"], None, dtype=object)
            for row, tag in (tags or {}).items():
                values[row] = tag
            return cls._sort_order(values, descending)
        if column == POSITION_COLUMN:
            descending = False
        key = (column, bool(descending))
        order = table["orders"].get(key)
        if order is None:
            if column == POSITION_COLUMN:
                order = np.arange(table["n"], dtype=np.intp)
            else:
                order = cls._sort_order(table["cols"][column], descending)
            table["orders"][key] = order
        return order

    @staticmethod
    def _position_of(table, order, cluster_id):
        """Position of a cluster ID in ``order``, or None."""
        if cluster_id is None:
            return None
        try:
            cluster_id = int(cluster_id)
        except (TypeError, ValueError):
            return None
        rows = np.flatnonzero(table["ids"] == cluster_id)
        if len(rows) == 0:
            return None
        hits = np.flatnonzero(order == rows[0])
        return int(hits[0]) if len(hits) else None

    @classmethod
    def _position_of_record(cls, table, order, record):
        """Position of a selected cluster's catalog record in ``order``, or None. The sky
        position must match too: another algorithm's catalog can reuse the ID."""
        index = cls._position_of(table, order, record.get("ID_UNIQUE_CLUSTER"))
        if index is None:
            return None
        row = order[index]
        for column, field in (
            ("ra", "RIGHT_ASCENSION_CLUSTER"), ("dec", "DECLINATION_CLUSTER"),
        ):
            value = record.get(field)
            if value is None or not abs(float(value) - table[column][row]) < 1e-4:
                return None
        return index

    @classmethod
    def _tags_by_row(cls, table, tagged_rows):
        """{catalog row: tag} for the tagged clusters the table lists."""
        tags = {}
        catalog_order = cls._order(table, POSITION_COLUMN, False)
        for record in tagged_rows or []:
            row = cls._position_of_record(table, catalog_order, record)
            if row is not None and record.get("cluster_tag") in TAG_COLOURS:
                tags[row] = record["cluster_tag"]
        return tags

    @staticmethod
    def _format_row(table, row, position, tag=None):
        """Row dict for catalog row ``row`` shown at 1-based ``position``."""
        out = {
            "id": int(table["ids"][row]),
            POSITION_COLUMN: int(position),
            TAG_COLUMN: tag.capitalize() if tag else "",
        }
        for col_id, values in table["cols"].items():
            out[col_id] = BrowseCallbacks._format_value(values[row], _FORMATS[col_id])
        return out

    @classmethod
    def _page_rows(cls, table, order, page, page_size, tags=None):
        """Row dicts of one page of ``order``."""
        tags = tags or {}
        start = page * page_size
        return [
            cls._format_row(table, row, start + offset + 1, tags.get(row))
            for offset, row in enumerate(order[start:start + page_size].tolist())
        ]

    @staticmethod
    def _cursor(table, order, index):
        """browse-state-store value for position ``index``."""
        row = int(order[index])
        return {
            "index": int(index),
            "id": int(table["ids"][row]),
            "ra": _finite_or_none(table["ra"][row]),
            "dec": _finite_or_none(table["dec"][row]),
        }

    @staticmethod
    def _highlight(index, page, page_size):
        """Style for the cursor row when it is on the page shown ("id" is not a column,
        so a filter_query on it is not reliable: address the row by its page index)."""
        if index is None:
            return []
        row = index - page * page_size
        if not 0 <= row < page_size:
            return []
        return [{"if": {"row_index": int(row)}, **HIGHLIGHT_STYLE}]

    @classmethod
    def _row_styles(cls, order, index, page, page_size, tags):
        """Tag colours of the page's rows, then the cursor row."""
        start = page * page_size
        page_tags = {
            offset: tags[row]
            for offset, row in enumerate(order[start:start + page_size].tolist())
            if row in tags
        }
        styles = [
            {"if": {"row_index": offset}, "backgroundColor": TAG_COLOURS[tag]}
            for offset, tag in page_tags.items()
        ]
        cursor = cls._highlight(index, page, page_size)
        if cursor and cursor[0]["if"]["row_index"] in page_tags:
            cursor = [{"if": cursor[0]["if"], **TAGGED_HIGHLIGHT_STYLE}]
        return styles + cursor

    @staticmethod
    def _export_frame(table, order, tags):
        """Every listed cluster in table order, with unrounded catalog values."""
        columns = {}
        for col_id, values in table["cols"].items():
            if values.dtype.kind in "iuf":  # FITS arrays may be big-endian
                values = values.astype(values.dtype.newbyteorder("="))
            columns[EXPORT_HEADERS[col_id]] = values[order]
            if col_id == "ID_UNIQUE_CLUSTER":
                columns["cluster_tag"] = [tags.get(row, "") for row in order.tolist()]
        return pd.DataFrame(columns)

    @staticmethod
    def _summary(n, column, descending, index):
        if column == POSITION_COLUMN:
            sort_text = "catalog order"
        else:
            sort_text = f"sorted by {column} {'↓' if descending else '↑'}"
        parts = [f"{n} cluster{'s' if n != 1 else ''}", sort_text]
        if index is not None:
            parts.append(f"{index + 1} / {n}")
        return " · ".join(parts)

    # ------------------------------------------------------------------
    # Filtered rows (cached)
    # ------------------------------------------------------------------

    def _table_for(self, algorithm, meta, applied, live):
        """Filtered cluster table for the map on screen, from the cache when unchanged."""
        values = MainPlotCallbacks.effective_filter_values(applied, live)
        dropped_for = (meta or {}).get("ranges_dropped_for")
        drop_ranges = bool(dropped_for) and dropped_for == applied_fingerprint(applied)

        data = self.data_loader.load_data(algorithm)
        merged = data["data_detcluster_mergedcat"]
        contents = values.get(UPLOAD_CONTENTS_KEY)
        upload_digest = hashlib.md5(contents.encode("utf-8")).hexdigest() if contents else None
        frozen = json.dumps(
            {k: v for k, v in values.items() if k not in (UPLOAD_CONTENTS_KEY, UPLOAD_FILENAME_KEY)},
            sort_keys=True,
            default=str,
        )
        # Rows depend only on the catalog and the filters: a redraw of display options
        # (new rendered-meta-store, same filters) reuses the cached table
        key = (
            algorithm, id(merged), len(merged),
            drop_ranges, frozen, upload_digest, values.get(UPLOAD_FILENAME_KEY),
        )
        with self._cache_lock:
            table = self._cache.get(key)
            if table is not None:
                self._cache.move_to_end(key)
                return table

        _t = time.perf_counter()
        kw = MainPlotCallbacks.filter_kwargs_from_values(values, drop_ranges=drop_ranges)
        subset = self.trace_creator.selected_clusters(
            data, matching_clusters=bool(values.get(MATCHING_KEY)), **kw
        )
        table = self._build_table(subset)
        logger.debug(
            f"Browse table [{algorithm}]: {table['n']} clusters in {time.perf_counter() - _t:.2f}s"
        )
        with self._cache_lock:
            self._cache[key] = table
            self._cache.move_to_end(key)
            while len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)
        return table

    # ------------------------------------------------------------------
    # Callback
    # ------------------------------------------------------------------

    def browse_response(
        self, triggered, meta, sort_by, page_current, active_cell, key_data,
        applied, live, algorithm_dropdown, cursor_state, page_size, plot_selection=None,
        selected_record=None, tagged_rows=None,
    ):
        """Outputs of update_browse_table for the switch already on.

        ``triggered`` is the set of "<id>.<prop>" that fired.
        """
        no_change = (no_update,) * N_OUTPUTS
        page_size = int(page_size) if page_size else DEFAULT_PAGE_SIZE
        algorithm = (meta or {}).get("algorithm")
        if not algorithm:
            return [], no_update, 1, 0, [], None, NOT_RENDERED, None, no_update
        if algorithm_dropdown and algorithm != algorithm_dropdown:
            logger.debug(f"Browse: map shows {algorithm}, dropdown says {algorithm_dropdown}")
        if self.trace_creator is None:
            return [], no_update, 1, 0, [], None, "Browse unavailable", None, no_update

        try:
            table = self._table_for(algorithm, meta, applied, live)
        except Exception as e:
            logger.exception(f"Browse table failed: {e}")
            return [], no_update, 1, 0, [], None, f"Browse unavailable: {e}", None, no_update

        n = table["n"]
        column, descending = self._resolve_sort(sort_by, table)
        tags = self._tags_by_row(table, tagged_rows)
        order = self._order(table, column, descending, tags)
        page_count = self._page_count(n, page_size)
        index = self._position_of(table, order, (cursor_state or {}).get("id"))
        page = int(page_current or 0)
        focus = no_update
        active_cell_out = None  # a step or refresh drops the clicked cell

        # Paging and sorting also clear the table's active cell, so it can fire along with
        # them: an empty cell is not a click and must not hide the other trigger
        if not active_cell:
            triggered = triggered - {"browse-table.active_cell"}
            if not triggered:
                return no_change

        if "browse-table.active_cell" in triggered:
            clicked = self._position_of(table, order, active_cell.get("row_id"))
            if clicked is None:
                row = active_cell.get("row")
                if row is None:
                    return no_change
                clicked = page * page_size + int(row)
            if not 0 <= clicked < n:
                return no_change
            index = clicked
            page = index // page_size
            focus = True
            active_cell_out = no_update
        elif "plot-selection-store.data" in triggered:
            # Clicked on the map: show its row. Already selected there, so no focus
            selection = plot_selection or {}
            if selection.get("algorithm") != algorithm:
                return no_change  # IDs of another catalog
            index = self._position_of(table, order, selection.get("id"))
            if index is None:
                return no_change
            page = index // page_size
        elif triggered & {"browse-prev-btn.n_clicks", "browse-next-btn.n_clicks", "browse-key-store.data"}:
            if "browse-key-store.data" in triggered:
                delta = (key_data or {}).get("delta")
                if delta not in (1, -1):
                    return no_change
            else:
                delta = 1 if "browse-next-btn.n_clicks" in triggered else -1
            index = self._step_index(index, delta, n)
            if index is None:
                return no_change
            page = index // page_size
            focus = True
        elif "browse-mode-switch.value" in triggered:
            if selected_record:
                # Keep the selected cluster, listed or not: no focus, which would select
                # another one or move the map
                index = self._position_of_record(table, order, selected_record)
                page = index // page_size if index is not None else 0
            else:
                # Nothing selected: start at the first row and zoom to it
                index = 0 if n else None
                page = 0
                if index is not None:
                    focus = True
        elif triggered == {"tagged-clusters-store.data"} and column != TAG_COLUMN:
            # Tagging moves no row: stay on the page, and keep the clicked cell so the
            # arrow keys still work in the table
            page = min(max(page, 0), page_count - 1)
            active_cell_out = no_update
        elif "browse-table.page_current" in triggered:
            page = min(max(page, 0), page_count - 1)
        elif (index is None and not (cursor_state or {}).get("id")
              and triggered <= {"rendered-meta-store.data"}):
            # A display-option redraw with no cursor: stay on the page being read
            page = min(max(page, 0), page_count - 1)
        else:
            # Sort change, new render / filters, or a tag while sorted by tag: follow the cursor
            page = index // page_size if index is not None else 0

        cursor = self._cursor(table, order, index) if index is not None else None
        if focus is True:
            focus = {"id": cursor["id"], "ra": cursor["ra"], "dec": cursor["dec"], "ts": time.time()}
        return (
            self._page_rows(table, order, page, page_size, tags),
            self._columns_for(table),
            page_count,
            page,
            self._row_styles(order, index, page, page_size, tags),
            active_cell_out,
            self._summary(n, column, descending, index),
            cursor,
            focus,
        )

    def _setup_browse_table_callback(self):
        @self.app.callback(
            [
                Output("browse-table", "data"),
                Output("browse-table", "columns"),
                Output("browse-table", "page_count"),
                Output("browse-table", "page_current"),
                Output("browse-table", "style_data_conditional"),
                Output("browse-table", "active_cell"),
                Output("browse-summary", "children"),
                Output("browse-state-store", "data"),
                Output("browse-focus-store", "data"),
            ],
            [
                Input("browse-mode-switch", "value"),
                Input("rendered-meta-store", "data"),
                Input("browse-table", "sort_by"),
                Input("browse-table", "page_current"),
                Input("browse-table", "active_cell"),
                Input("browse-prev-btn", "n_clicks"),
                Input("browse-next-btn", "n_clicks"),
                Input("browse-key-store", "data"),
                # Apply filters patches the map without touching rendered-meta-store
                Input("applied-filters-store", "data"),
                Input("plot-selection-store", "data"),
                Input("tagged-clusters-store", "data"),
            ],
            [
                State("algorithm-dropdown", "value"),
                State("browse-state-store", "data"),
                State("browse-table", "page_size"),
                State("matching-clusters-switch", "value"),
                # State, not Input: the table itself changes the selection
                State("selected-cluster-merged-record", "data"),
                *FILTER_STATES,
            ],
            prevent_initial_call=True,
        )
        def update_browse_table(
            enabled, meta, sort_by, page_current, active_cell, _prev, _next, key_data,
            applied, plot_selection, tagged_rows, algorithm_dropdown, cursor_state, page_size,
            matching_clusters, selected_record,
            *filter_values,
        ):
            if not enabled:
                return (no_update,) * N_OUTPUTS
            triggered = {t["prop_id"] for t in (callback_context.triggered or [])}
            live = dict(zip(FILTER_KEYS, filter_values))
            live[MATCHING_KEY] = matching_clusters
            return self.browse_response(
                triggered, meta, sort_by, page_current, active_cell, key_data,
                applied, live, algorithm_dropdown, cursor_state, page_size, plot_selection,
                selected_record, tagged_rows,
            )

    def _setup_browse_export_callback(self):
        @self.app.callback(
            [
                Output("browse-export-download", "data"),
                Output("browse-summary", "children", allow_duplicate=True),
            ],
            [Input("browse-export-btn", "n_clicks")],
            [
                State("rendered-meta-store", "data"),
                State("browse-table", "sort_by"),
                State("applied-filters-store", "data"),
                State("tagged-clusters-store", "data"),
                State("matching-clusters-switch", "value"),
                *FILTER_STATES,
            ],
            prevent_initial_call=True,
        )
        def export_browse_table(
            n_clicks, meta, sort_by, applied, tagged_rows, matching_clusters, *filter_values
        ):
            """Download every listed cluster, in table order, as CSV."""
            if not n_clicks:
                return no_update, no_update
            algorithm = (meta or {}).get("algorithm")
            if not algorithm:
                return no_update, NOT_RENDERED
            live = dict(zip(FILTER_KEYS, filter_values))
            live[MATCHING_KEY] = matching_clusters
            try:
                table = self._table_for(algorithm, meta, applied, live)
                tags = self._tags_by_row(table, tagged_rows)
                order = self._order(table, *self._resolve_sort(sort_by, table), tags)
                content = self._export_frame(table, order, tags).to_csv(index=False)
            except Exception as e:
                logger.exception(f"Browse export failed: {e}")
                return no_update, f"Export failed: {e}"
            filename = f"clusters_{algorithm}_{time.strftime('%Y%m%d_%H%M%S')}.csv"
            logger.info(f"Browse export: {table['n']} clusters to {filename}")
            return dcc.send_string(content, filename), no_update


def _finite_or_none(value):
    value = float(value)
    return value if math.isfinite(value) else None
