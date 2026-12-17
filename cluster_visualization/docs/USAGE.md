# Cluster Visualization - Quick Usage Guide

## 🔧 Prerequisites

**Required**: Python 3.14, managed automatically by `uv` in the project virtual environment. EDEN-3.1 activation is not required.
```bash
./setup_venv.sh
```

**Remote Access**: One `ssh` command, run on your own computer, opens the tunnel and starts the app; the app also prints it at startup. See [Quick Remote Access Setup](https://github.com/virajnistane/EuclidClusterViz/blob/main/README.md#quick-remote-access-setup).

## 🎯 Interactive Dash Application

**Solution**: Interactive HTML visualizations with algorithm comparison functionality.

## ✅ USAGE METHODS

### 1. **NEW: Interactive Dash App** (Recommended)
```bash
./cluster_visualization/scripts/run_dash_app_venv.sh
```
- 🆕 **Real-time interactive web application**
- 🆕 **Opens in your own browser** at http://localhost:8050
- 🆕 **Manual render button** for performance control - select options then click "Render clusters" (later "Re-render · <algorithm>")
- 🆕 **Apply filters** - filter changes take effect with one sticky "Apply filters" button, which re-sends only the cluster traces
- 🆕 **Live algorithm switching** between PZWAV, AMICO, and "PZWAV and AMICO"
- 🆕 **Display section** controls for polygons and MER tiles (update live, using the last-applied filters)
- 🆕 **No file generation needed** - works with live data
- 🆕 **Automatic virtual environment setup** - handles all dependencies
- ✅ **Zoom, pan, hover** with real-time updates

### 2. Universal Launcher
```bash
./launch.sh
```
- Interactive menu with all options including new Dash app
- Tests dependencies automatically
- Provides fallback options
- Provides interactive web interface

### 4. Algorithm-Specific Generation
```

## 🎯 Current Features

| Feature | Status | Description |
|---------|--------|-------------|
| Algorithm Comparison | ✅ **Working** | Switch between PZWAV, AMICO, and BOTH algorithms |
| Cluster Matching | ✅ **Working** | Visual matching of PZWAV-AMICO pairs (BOTH mode) |
| Cluster Analysis Tab | ✅ **Working** | Cutouts, CATRED boxes, mask overlays |
| Trace Management | ✅ **Working** | Hide/show and clear controls for all overlays |
| Interactive Dash App | ✅ **Working** | Real-time controls, tabbed interface |
| CATRED Integration | ✅ **Working** | High-resolution catalog with PHZ analysis |
| Mosaic Overlays | ✅ **Working** | Background images and mask visualization |
| Polygon Fill Toggle | ✅ **Working** | Toggle CORE polygon fill on/off |
| CL-tile Information Toggle | ✅ **NEW** | Color clusters by tile; optionally show MER tile polygons |
| Interactive Controls | ✅ **Working** | Zoom, pan, aspect ratio, size adjustment |
| Performance Optimization | ✅ **Working** | Client-side filtering, tile caching, smart rendering |
| Matched-cluster ovals | ✅ **NEW** | Need both catalogs (hint under the switch); ovals follow pans and zooms |

## 🚀 Immediate Solution

**Right now, you can use:**
```bash
# Interactive Dash app via launcher
./launch.sh
```

All methods provide comprehensive visualization with:
- ✅ **Algorithm Comparison**: PZWAV (7,437 clusters) vs AMICO (25,843 clusters) vs "PZWAV and AMICO"
- ✅ **Cluster Matching**: Visual indication of matched PZWAV-AMICO pairs
- ✅ **Cluster Analysis**: Dedicated tab for cutouts, CATRED boxes, and mask overlays
- ✅ **CATRED Integration**: High-resolution catalog with PHZ probability plots
- ✅ **Cluster-ID Upload Filtering**: In the **Filters** section, upload `.txt`, `.dat`, or `.csv` files to constrain merged-catalog views (applied with **Apply filters**, removed with **Clear**); multi-column `.dat` files use the first column as the ID list
- ✅ **Mosaic & Mask Overlays**: Background images and coverage visualization
- ✅ **Trace Management**: Independent control of all overlay layers
- ✅ **Interactive Controls**: Zoom, pan, and the **Display** section (polygon fill, MER tiles, aspect ratio)
- ✅ **Tile Information Control**: Toggle to show/hide tile coloring and MER tile polygons
- ✅ **Smart Filtering**: Redshift, SNR, richness and cluster-ID filters applied with **Apply filters**; pending changes show a "Not applied" tag, and only the cluster traces are rebuilt
- ✅ **PHZ Cluster Data Filtering**: PHZ cluster-data plots follow the same algorithm, viewport, SNR, redshift, and uploaded ID constraints as the current view; refresh them with the Refresh button, the sub-tab, or the bins slider
- ✅ **Hover Information**: Detailed cluster, tile, and catalog data with optional tile IDs
- ✅ **Color-coded Tiles**: Each tile has unique colors for identification (when enabled)
- ✅ **Viewport Zoom Guidance**: Real-time indicator showing zoom level and rendering readiness for matched clusters

## Notes on Current Behavior

- The CATRED render button is enabled only when MER tiles are shown and the current plot window is zoomed to less than 2 degrees in both RA and Dec.
- The CATRED zoom check uses the current plot layout as a fallback when Plotly emits partial `relayoutData`, so switching between pan and zoom tools should no longer incorrectly disable the button.

## 🆕 Recent UI Improvements

### Galaxy z histogram

**PHZ Analysis → Galaxy z** histograms the PHZ_MEDIAN of the galaxies on the map in the current view:

- the CATRED MER-tile render, the CATRED box around a cluster and the cluster members, one overlaid histogram
  each on shared bins (counts; **Log y** for a log axis, **Bins** for the bin count);
- it follows pans, zooms, legend toggles (a set hidden on the map is left out) and the CATRED coverage threshold;
- with a cluster selected, its Z_CLUSTER is a dashed line labelled with the value and cluster ID; with no cluster
  selected there is no line.

Nothing is plotted until CATRED is rendered (zoom in) or a cluster's members are shown.
See the [Galaxy z Histogram Guide](GALAXY_Z_HISTOGRAM_GUIDE.md).

### External Catalogs

The **External catalogs** sidebar section puts galaxy and cluster catalogs on the map: give a file path on the
cluster, choose **Galaxies** or **Clusters**, map its columns (RA and Dec required; the rest optional) and switch it on.

- **Galaxies** (spec-z, OBJECT_ID, MER tile, cluster ID): **Load CATRED near shown galaxy catalogs** marks the
  matching CATRED sources (by OBJECT_ID when mapped, else by position); clicking one shows its p(z) with the
  catalog's spec-z.
- **Clusters** (name, redshift, mass, richness, SNR; e.g. SPT, Planck): **Cross-match shown cluster catalogs**
  links each external cluster to the Euclid clusters within the catalog's radius and Δz/(1+z), and clicking a
  Euclid cluster lists its **Known counterparts** in the cluster card.

**Filters → External catalogs** keeps only the clusters with (or without) a match in the chosen catalogs.
See the [External Catalogs Guide](GALAXY_CATALOGS_GUIDE.md).

### Browse Mode

- **Browse** switch in the header, next to the view buttons: opens a table below the
  map listing every cluster that passes the applied filters, over the whole sky
  (render the map first).
- Click a column header to sort (SNR descending by default; missing values last;
  `#` gives the catalog order). The table shows 15 rows per page.
- Click a row, use **◀** / **▶**, or press `j` (previous) / `l` (next) to step through clusters. Each
  one is selected as with a left click and zoomed to as with **Zoom to cluster**. In
  the Aladin view, Aladin moves to it; in the Globe view, the map opens on it.
- The table is refreshed after **Render** and **Apply filters**.

See the [Browse Mode Guide](BROWSE_MODE_GUIDE.md).

### Globe View and Large Catalogs

- **Globe** button in the header: whole-sky view with cluster density (HEALPix
  cells) and CL-tile outlines. Zooming the globe in switches to the 2-D map at
  the same place; zooming the map far out switches back.
- Large catalogs are sent to the browser only around the current view; when the
  view holds too many clusters a density map is shown until you zoom in. An
  "Updating clusters…" pill shows while new clusters load.

### Cluster Tools Overlays

- **Image cutout**: Opacity and Colour scale restyle a cutout already on the map
  immediately; Hide/Show and Clear run in the browser.
- **Healpix mask cutout**: built like the sidebar mask, using the sidebar's Mask
  type and "Show inverted" setting; works near MER tile edges and is its own layer
  (its Hide/Clear do not touch the viewport mask, and vice versa).
- The whole-tile MER mosaic now lines up with cutouts and CATRED.
- Clicking CATRED or member points opens their p(z), also after members are
  loaded; clicking a cluster no longer jumps to the p(z) tab.

### CL-tile Information Toggle

Located in the **Merged Clusters** section:
- **Enabled by default** — shows tile-based colors and MER tile polygons
- **Disable to improve performance** — removes MER tile polygon rendering (O(9 × 366ms) per render)
- When disabled: clusters use flat algorithm colors (PZWAV: royal blue, AMICO: tomato) and hover shows `Cluster (PZWAV)` without tile suffix
- **Tile Definition Caching**: Tile metadata is cached in memory after first load to eliminate repeated JSON file reads

### Matched Clusters

The **Show matched clusters (CAT-CL)** switch in Filters draws an oval around each matched PZWAV–AMICO pair. It needs both catalogs: set the Detection algorithm to **PZWAV and AMICO** (the hint under the switch says so while it is disabled). Press **Apply filters** to show or hide the ovals; after that they follow the map as you pan and zoom. See [Zoom-Based Oval Rendering](ZOOM_BASED_OVAL_RENDERING.md).

## 📖 Detailed Feature Guides

For in-depth information on specific features:
- **[Cluster Analysis](CLUSTER_ANALYSIS_GUIDE.md)** - Cutouts, CATRED boxes, mask overlays, trace management
- **[External Catalogs](GALAXY_CATALOGS_GUIDE.md)** - Add galaxy (NED, Euclid spec-z) or cluster (SPT, Planck) catalogs by mapping their columns; CATRED matches, spec-z on p(z), cross-match with the Euclid clusters, cluster filter
- **[Configuration](CONFIGURATION_GUIDE.md)** - Setup and configuration options
- **[Tile Caching & Controls](TILE_CACHING_AND_CONTROLS.md)** - CL-tile toggle, tile definition caching, performance
- **[Zoom-Based Oval Rendering](ZOOM_BASED_OVAL_RENDERING.md)** - Matched cluster rendering with viewport indicator
- **[View Modes](VIEW_MODE_SWITCHING_GUIDE.md)** - Standard, Globe and Aladin views
- **[Browse Mode](BROWSE_MODE_GUIDE.md)** - Sortable table of the filtered clusters; step through them with j / l
- **[Galaxy z Histogram](GALAXY_Z_HISTOGRAM_GUIDE.md)** - PHZ_MEDIAN of the CATRED galaxies and members in view, with the selected cluster's Z_CLUSTER
- **[Viewport Optimization](VIEWPORT_OPTIMIZATION.md)** - Cluster culling, density map, CATRED clipping
- **[Disk Caching](DISK_CACHING_IMPLEMENTATION.md)** - Parquet catalog and members caches
- **[Remote Access](https://github.com/virajnistane/EuclidClusterViz/blob/main/README.md#quick-remote-access-setup)** - SSH port forwarding setup

## 🎉 Problem Solved

Your original issue with Jupyter notebook widget display in VS Code is **completely resolved**. The Dash app provides reliable, interactive visualizations with comprehensive algorithm comparison capabilities.

---

## Using Aladin Lite View

The Aladin Lite view replaces the Plotly scatter plot with a real sky image renderer (Aladin Lite v3, loaded from CDN). Cluster catalog entries and CATRED sources are overlaid as clickable markers on top of the sky survey.

### Step-by-step walkthrough

**Step 1 — Zoom the main plot in far enough**

Zoom into the Plotly scatter plot until it is `[view] aladin_enter_fov` wide or less (0.25° by default); how many clusters are in view does not matter. A cue above the map shows the current width and fills a bar as you zoom in; at the threshold it reads *"★ Aladin view available · click to open"*, and the Aladin View button in the header (`view-mode-aladin-btn`) is enabled. Right-clicking a cluster and choosing **Zoom to cluster** zooms straight to that width around it.

**Step 2 — Click the "Aladin View" button in the header**

Click the **Aladin View** button in the toggle group at the top of the page. The Plotly container (`plotly-view-container`) is hidden and the Aladin container (`aladin-view-container`) is shown. A skeleton loading animation appears while Aladin Lite initialises.

Alternatively, switch the **Image Source** radio selector (in the Mosaic sidebar) from *MER Mosaic* to *Aladin Sky* — this achieves the same mode switch.

**Step 3 — Pick a sky survey from the dropdown**

Once in Aladin mode, a survey dropdown (`aladin-survey-dropdown`) appears in the Mosaic sidebar. Available surveys:

| Label | HiPS identifier |
|-------|----------------|
| DSS2 Color | `P/DSS2/color` |
| Euclid VIS Q1 | `CDS/P/Euclid/Q1/VIS` |
| Euclid NIR Q1 (color) | `CDS/P/Euclid/Q1/NIR` |
| 2MASS H | `P/2MASS/H` |
| WISE W1 | `P/allWISE/color` |

The survey value is read as a `State` by `push_overlay_data`, so it is captured on the next overlay refresh (mode switch, viewport change, or CATRED-ready event) rather than triggering an immediate reload by itself.

**Step 4 — Apply SNR / redshift filters**

The SNR range sliders (`snr-range-slider-pzwav`, `snr-range-slider-amico`) and the redshift range slider (`redshift-range-slider`) are wired as `State` inputs (not `Input` triggers) to the server-side `push_overlay_data` callback in `aladin_callbacks.py`. This means the overlay re-pushes whenever the mode switches to `"aladin"`, the viewport cluster count changes, or a CATRED render completes — and the current slider values are captured at that moment. Filters change the main plot only when you press **Apply filters**; to force an overlay refresh after applying, switch away from Aladin mode and back.

Cluster entries in the overlay payload include `SNR` and `Z` fields so that the JS bridge can display them in a popup when a source is clicked.

**Step 5 — Click sources in Aladin to select/inspect them**

Clicking a source marker in the Aladin view fires a clientside event that writes to `aladin-click-store`. The `aladin-click-poll-interval` (500 ms, enabled only in Aladin mode) polls that store and exposes the selected source's metadata (cluster ID, SNR, redshift) in the sidebar.

---

## Using ESA Sky View

ESA Sky is an alternative sky viewer provided by ESA, embedded as an iframe. It displays the same cluster and CATRED catalog overlays as the Aladin view, plus HEALPix mask tile centroids.

### How to activate

ESA Sky mode is activated by setting `view-mode-store` to `"esasky"`. The current production UI (header toggle and Image Source radio) only exposes `"plotly"` and `"aladin"` as options; ESA Sky mode can be triggered programmatically or via a custom extension of the view-mode toggle.

### What the iframe shows

When `view-mode-store` equals `"esasky"`, the server-side callback in `esasky_callbacks.py` (`push_overlay_data`) builds a JSON payload containing:

- **`clusters`** — all merged-catalog entries for the selected algorithm, each with `ra`, `dec`, `name` (cluster ID), `SNR`, and `Z` fields.
- **`catred`** — CATRED source positions (`ra`, `dec`) currently loaded in the sidebar.
- **`mask`** — centroid RA/Dec for each loaded HEALPix mask tile (from `mosaic_handler.traces_cache`).
- **`viewport`** — RA/Dec centre and FOV derived from the current Plotly figure axes.

This payload is pushed to `esasky-overlay-data-store`. The clientside JS bridge in `ui_callbacks.py` reads the store and calls `postMessage` on the ESA Sky iframe to pan the view and add catalog overlays.

### Interaction model

ESA Sky runs entirely within its iframe; all pan/zoom and source inspection happens inside the iframe's own UI. The Dash app only controls the initial viewport and catalog overlay via `postMessage`. There are no Dash callbacks that read back click events from the ESA Sky iframe.

---

## Switching Image Source

The **Image Source** radio selector (`image-source-radio`, id) in the Mosaic sidebar controls which background renderer is used in the main view area.

| Radio value | Effect |
|-------------|--------|
| `mosaic` | Standard Plotly scatter view; MER mosaic and HEALPix mask overlays are available via the sidebar controls below. The `mer-mosaic-controls` div is shown. |
| `aladin` | Switches to Aladin Lite view (same as clicking the Aladin View header button). The MER mosaic controls div is hidden; the survey dropdown is shown instead. |

When `mosaic` is selected the `aladin-survey-dropdown` is hidden (`display: none`). When `aladin` is selected, the `mer-mosaic-controls` wrapper div is hidden and the survey dropdown appears. Both transitions are handled client-side by the `view-mode-store` watcher callback in `ui_callbacks.py`, so no server round-trip is needed.
