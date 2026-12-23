## Browse Mode Guide

## Overview

Browse mode lists every cluster that passes the applied filters, over the whole sky, in a sortable table below the map. Selecting a row zooms to that cluster and selects it as a left click would, so you can step through a catalog one cluster at a time (for example, by decreasing SNR) without hunting for markers on the map.

The implementation:

- `cluster_visualization/ui/esasky_view.py` — the **Browse** switch in the header (`browse-mode-switch`)
- `cluster_visualization/ui/layout.py` — the panel below the map (`_create_browse_panel`: Prev / Next buttons, summary, `browse-table`)
- `cluster_visualization/callbacks/browse_callbacks.py` — `BrowseCallbacks`: filtered rows, server-side sorting and paging, the current-cluster cursor
- `cluster_visualization/ui/cluster_context_menu.js` — `window.cvBrowseFocus` (zoom in the current view) and the `j` / `l` keys
- `cluster_visualization/callbacks/cluster_modal_callbacks.py` — selects the browsed cluster (`select_browsed_cluster`) and reports a cluster clicked on the map or in Aladin to the table (`plot-selection-store`)

---

## Opening Browse Mode

The **Browse** switch is in the page header, next to the Standard / Globe / Aladin view buttons. Turning it on opens the browse panel below the map. If a cluster is already selected, it stays selected: the table opens on its page with its row highlighted, and the view does not move. If the table does not list it, no row is highlighted. With nothing selected, Browse goes to the first row: that cluster is selected and the view zooms to it. Turning it off hides the panel. The panel sits outside the view containers, so it stays visible in the Standard, Globe and Aladin views.

Render the map first. Until then the panel shows "Render the map to browse clusters" and the table is empty.

---

## The Table

### Which clusters are listed

The table holds every cluster that passes the filters of the last **Render** or **Apply filters**: redshift, SNR, richness, the uploaded cluster-ID list, external-catalog matches and **Show matched clusters**. These are the same clusters that the map and the globe draw, taken over the **whole sky** rather than only the current view. Filter changes that are not yet applied do not change the table.

The table follows the algorithm of the map on screen. If you change the algorithm dropdown without re-rendering, the table keeps showing the rendered one.

### Columns

| Column | Catalog field | Format |
|---|---|---|
| `#` | — | Position of the row in the current order (1-based) |
| ID | `ID_UNIQUE_CLUSTER` | integer |
| Tag | — | `Good`, `Bad` or `Dubious`; empty when the cluster is not tagged |
| Cross ID | `CROSS_ID_CLUSTER` | integer |
| RA | `RIGHT_ASCENSION_CLUSTER` | 5 decimals |
| Dec | `DECLINATION_CLUSTER` | 5 decimals |
| z | `Z_CLUSTER` | 3 decimals |
| SNR | `SNR_CLUSTER` | 1 decimal |
| Richness ZP | `RICHNESS_ZP` | 1 decimal |
| Richness RS | `RICHNESS_RS` | 1 decimal |
| Det | `DET_CODE_NB` | `PZWAV` (2), `AMICO` (1), any other code as text |

Only the columns whose field is in the catalog are shown. Missing or NaN values appear as `—`.

### Tags

A tagged cluster shows its tag in the **Tag** column, and its whole row is tinted in the tag's colour: green for good, red for bad, yellow for dubious. The table updates as soon as a tag is added, changed or removed, whether from the quick-tag buttons, the `G` / `B` / `D` keys, the tagging panel or the right-click menu, and stays on the page shown. If the current cluster is tagged, its row keeps the tag colour and is marked by bold text and blue lines above and below.

Sort on **Tag** to bring tagged clusters together; untagged ones come last. While sorted this way, a new tag can move the current cluster to another page, and the table follows it.

A tag is matched on the cluster ID and its sky position, so a tag made in the PZWAV catalog does not appear on an AMICO cluster that has the same ID. Tags last for the browser session; save them from **Cluster Tools → Tagging and export**.

### Sorting

Click a column header to sort on it, and click again to change direction. One column is sorted at a time.

- The default order is **SNR, descending**. Clearing the sort returns to it.
- Numbers sort numerically and text sorts alphabetically. Ties keep catalog order.
- Missing values (`—`, NaN) always come **last**, whichever the direction.
- Sorting on `#` gives the **catalog order** (the order of the merged catalog, ascending only).

### Summary and paging

The toolbar summary reads, for example, `1243 clusters · sorted by SNR_CLUSTER ↓ · 7 / 1243`. It gives the number of listed clusters, the sort (or "catalog order") and the position of the current cluster once one is selected.

The table shows **15 rows per page**, all visible without scrolling inside the table. Use the page controls under the table to move between pages. The current cluster's row is highlighted.

---

## Exporting the Table

**Export CSV** in the toolbar downloads the table through the browser as `clusters_<algorithm>_<date>_<time>.csv`.

- It holds **every** listed cluster, not only the page shown, in the current sort order.
- Columns are those of the table under their catalog names, plus `cluster_tag` (`good`, `bad`, `dubious` or empty) after the ID. The detection algorithm is written as `DETECTION` (`PZWAV` / `AMICO`). The `#` column is left out.
- Values have full catalog precision, not the rounding of the table. Missing values are empty.

To save only the tagged clusters, with all their catalog columns, use **Save tagged CSV** in the tagging panel.

---

## Stepping Through Clusters

| Action | Effect |
|---|---|
| Click a row | Selects that cluster |
| **▶** / `l` | Next cluster in table order |
| **◀** / `j` | Previous cluster in table order |
| Arrow keys (in the table) | Move between cells; moving to another row selects it |
| Click a cluster on the map or in Aladin | The table opens on its page and highlights its row; the view does not move. Next / Previous continue from there |

- The first step with no cluster selected goes to the first row.
- Stepping stops at the first and last rows.
- The page follows the current cluster, so stepping past the end of a page turns to the next one.
- `j` and `l` work anywhere on the page while Browse is on. They are ignored while you type in an input, dropdown or table cell, while the right-click menu is open, and when Ctrl, Alt, Meta or Shift is held.

### What selecting a cluster does

Selecting a cluster does the same as **left-clicking** it on the map. The cluster details open in the right-hand panel, and the yellow box marks the cluster on the map. Its record is found by `ID_UNIQUE_CLUSTER`, so this also works for clusters outside the current view.

The cluster is then shown in the current view, using the same zoom as right-click **Zoom to cluster** (`window.cvFocusCluster`):

| View | What happens |
|---|---|
| **Standard** | The map is centred on the cluster at the `[view] aladin_enter_fov` width (0.25° by default), so the Aladin view becomes available |
| **Aladin** | Aladin moves to the cluster (`gotoRaDec`) at the `aladin_enter_fov` width (`setFov`). The hidden map moves too, so the Aladin markers are rebuilt around the new position. |
| **Globe** | The view switches to the Standard map, which then zooms to the cluster as above |

`aladin_enter_fov` is set in the `[view]` section of the configuration; see [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md).

---

## Refresh After Render or Apply Filters

The table is rebuilt after each **Render** and **Apply filters**. If the current cluster still passes the new filters, it stays selected and the table opens on its page. Otherwise, the cursor is cleared and the table returns to the first page. A sort change keeps the cursor in the same way.

---

## Notes and Limitations

- **Render first.** Browse lists the clusters of the rendered map; before the first render the table is empty.
- **Large catalogs are paged on the server.** Sorting and paging run in `BrowseCallbacks` (`sort_action` / `page_action` `"custom"`), so only the 15 rows of the current page are sent to the browser. The filtered rows are cached (the last 4 filter sets), so paging, sorting and stepping do not refilter the catalog.
- **Clicked clusters that are not listed** leave the table as it is: for example, when the algorithm dropdown was changed without rendering again.
- **Clusters without coordinates** are listed but cannot be zoomed to.
- When the switch is off, the table is not updated. Turning it back on refreshes it from the current render and filters and goes to the selected cluster, or to the first row if none is selected.
- Nothing is selected or zoomed when the switch turns on before a render, or when no cluster passes the filters.
