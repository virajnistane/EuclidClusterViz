## Galaxy z Histogram Guide

## Overview

The **Galaxy z** sub-tab of **PHZ Analysis** (right-hand panel) histograms the photometric redshift (`PHZ_MEDIAN`) of the galaxies drawn on the map in the current view. With a cluster selected, its `Z_CLUSTER` is drawn as a dashed line, so you can see at a glance whether the galaxies around a cluster pile up at its redshift.

The sub-tab sits between **CATRED source** and **Cluster data**. It follows the map: pans, zooms, legend toggles and new renders update it without a server round trip.

---

## What Is Counted

The plot has one overlaid histogram per galaxy set that is on the map in the current view:

| Set (legend label) | Map traces | Comes from |
|---|---|---|
| **CATRED MER tiles** | `CATRED … - MER Tile` | The CATRED render (zoomed in) |
| **CATRED box** | `CATRED … - Boxed` | Cluster Tools → CATRED box |
| **Members (ID n)** | `Members (ID n) …` | Cluster Tools → cluster members |
| **Members (ID n) ZP**, **Members (ID n) RS** | the same names | Cluster members with the **ZP vs. RS** filter: one histogram per branch |

- **Only the current view.** A galaxy counts only if it lies inside the map's current RA / Dec axis range. Pan or zoom and the counts change.
- **Legend toggles.** A set hidden on the map by clicking its legend entry is left out of the histogram.
- **Coverage threshold.** The CATRED coverage threshold slider filters the per-point redshifts together with the points, so the histogram shows the same galaxies as the map.
- **Members filters.** The members trace on the map is what counts, so the members filters apply.
- **Missing values.** Galaxies with a missing or non-finite `PHZ_MEDIAN` are dropped.
- **Not included:** clusters, external galaxy-catalog traces and the "CATRED near &lt;catalog&gt;" match markers.

All sets share the same bins and are plotted as counts (not normalized), with opacity 0.55 in overlay mode. Each legend entry gives the number of galaxies in parentheses, for example `CATRED box (312)`. The colours follow the map markers (the outline colour for open markers), with grey, orange and blue as fallbacks.

The title reads `PHZ_MEDIAN in view — N galaxies`, with the view's `RA a–b°, Dec c–d°` as a subtitle.

---

## The Z_CLUSTER Line

When a cluster is selected and its record has a finite `Z_CLUSTER`, a dashed red vertical line marks it, labelled at the top, for example `Z_CLUSTER = 0.734 (ID 1234)`. The bin range is widened to include it.

There is no line and no label when no cluster is selected, after **Deselect**, or when the cluster's `Z_CLUSTER` is missing.

---

## Controls

| Control | Effect |
|---|---|
| **Bins** | Number of bins, 10–100 in steps of 5 (default 40). The bins run from the lowest to the highest value of all sets (and `Z_CLUSTER` when shown), width = (max − min) / Bins. |
| **Log y** | Log scale on the y axis (galaxy counts). |

---

## Typical Workflow

1. Render the map and zoom in until the CATRED render is available, then render CATRED; or pick a cluster and use **Cluster Tools → CATRED box**.
2. Select the cluster (left click, Browse mode or right-click **Zoom to cluster**). The `Z_CLUSTER` line appears.
3. Show the cluster's members (**Cluster Tools → cluster members**). They get their own histogram on the same bins.
4. Open **PHZ Analysis → Galaxy z**. Pan or zoom to change the area; click legend entries on the map to compare sets; use **Log y** when CATRED dwarfs the members.

After a render, the PHZ panel no longer jumps to **Cluster data** if you are on **Galaxy z**. It only does that from the empty **CATRED source** sub-tab.

Member markers on the map also show `PHZ_MEDIAN` in their hover text.

---

## Empty State

With no CATRED galaxies or members in view, the plot reads:

> No CATRED galaxies or members in view.
> Render CATRED (zoom in) or show a cluster's members.

---

## How It Works

For developers. The histogram is computed in the browser from the map figure; the server only puts the redshifts on the traces.

- **Per-point redshifts.** Each galaxy trace carries its `PHZ_MEDIAN` values, aligned with its points, in `trace.meta.phz_median` (a list, NaN → `null`), built by `phz_meta()` in `cluster_visualization/src/visualization/trace_registry.py`.
  - CATRED render and box: `_add_manual_catred_traces` and `_add_catred_box_trace` in `cluster_visualization/src/visualization/traces.py`
  - Members: `_build_members_trace(..., phz_median=...)` in `cluster_visualization/callbacks/cluster_modal_callbacks.py`
  - Kept by `_reconstruct_catred` / `_reconstruct_members` when traces are rebuilt
- **Drawing.** `cluster_visualization/ui/galaxy_z_hist.js` (`window.cvGalaxyZ`: `collectSeries`, `buildFigure`, `refresh`) is inlined into the page by `cluster_visualization/src/cluster_dash_app.py`.
- **Callback.** `PHZCallbacks._setup_galaxy_z_callback` in `cluster_visualization/callbacks/phz_callbacks.py` is a clientside callback. It fires on `relayoutData` (pan / zoom), `restyleData` (legend toggles), map figure changes, the selected cluster (`selected-cluster-merged-record`), the Bins slider and the Log y switch. It reads the live map div after one animation frame and writes `phz-galaxy-z-plot` with `dash_clientside.set_props`. It redraws only while the Galaxy z sub-tab is showing; switching to the sub-tab draws it.
- **Layout.** `AppLayout._galaxy_z_tab_children` in `cluster_visualization/ui/layout.py` (`phz-galaxy-z-plot`, `phz-galaxy-nbins-slider`, `phz-galaxy-logy-switch`).
- **Tests.** `cluster_visualization/tests/test_galaxy_z_hist.py`.

---

## Notes and Limitations

- **Only what is on the map counts.** CATRED must be rendered, and it is only available when zoomed in enough. The CATRED box and the members must be loaded.
- **Members inside the view only.** Members outside the current RA / Dec range are not counted.
- **PHZ_MEDIAN only.** The PHZ_PDF grid and other redshift columns are not used.
- **Counts, not density.** A small members set looks small next to CATRED. Use **Log y**, or hide CATRED in the map legend.

---

## Related Guides

- [Cluster Analysis Guide](CLUSTER_ANALYSIS_GUIDE.md) — CATRED boxes, cluster members, trace management
- [Viewport Optimization](VIEWPORT_OPTIMIZATION.md) — CATRED clipping and the zoom needed for the CATRED render
- [Browse Mode Guide](BROWSE_MODE_GUIDE.md) — Stepping through clusters (each one selected sets the `Z_CLUSTER` line)
- [Usage Guide](USAGE.md)
