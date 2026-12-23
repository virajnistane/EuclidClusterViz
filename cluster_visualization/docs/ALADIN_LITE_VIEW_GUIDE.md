## Aladin Lite v3 View Guide

## Overview

Aladin Lite v3 is an interactive sky viewer developed by the CDS (Centre de Données astronomiques de Strasbourg). EuclidClusterViz embeds it as a secondary view mode alongside the standard Plotly scatter plot. When active, Aladin Lite replaces the Plotly panel and shows a real DSS/HiPS sky image centered on the selected cluster, with catalog overlay markers drawn for detected clusters and CATRED sources.

Key properties of the integration:

- The Aladin JS library is **not bundled** — it is lazy-loaded from the CDS CDN on first use.
- All Aladin interaction (initialization, catalog overlays, click handling) runs as **clientside JavaScript** inside Dash clientside callbacks; no round-trip to the Python server is required after the initial data push.
- A skeleton loading animation covers the viewer while the sky tiles are loading.

The implementation lives across these modules:

- `cluster_visualization/ui/aladin_view.py` — Dash layout component (`create_aladin_view`)
- `cluster_visualization/ui/marker_style.js` — reads marker styles from the Plotly traces and draws them for Aladin
- `cluster_visualization/callbacks/ui_callbacks.py` — clientside overlay builder and JS bridge (lazy-load, init, catalog overlays, click poll)

---

## Switching to Aladin View Mode

Two UI entry points control the view mode.

### Header toggle buttons

A `dbc.ButtonGroup` is placed in the page header (defined in `cluster_visualization/ui/esasky_view.py`):

- **Standard View** (`view-mode-plotly-btn`) — shows the Plotly RA/Dec scatter plot. Active (filled) by default.
- **Aladin View** (`view-mode-aladin-btn`) — shows the Aladin Lite sky viewer. Disabled (greyed out) until the map is zoomed in to `[view] aladin_enter_fov` (0.25° by default); the tooltip says so.

Clicking either button writes `'plotly'` or `'aladin'` to the `view-mode-store` `dcc.Store`. A single clientside callback watches that store and toggles `display` on `#plotly-view-container` and `#aladin-view-container`.

### Mosaic sidebar radio

Inside the Mosaic sidebar section (defined in `cluster_visualization/ui/data_controls.py`) a `dcc.RadioItems` with id `image-source-radio` offers:

- `"MER Mosaic"` — standard Plotly view with mosaic overlay
- `"Aladin Sky"` — identical to clicking the Aladin View header button

Selecting `"Aladin Sky"` writes `'aladin'` to `view-mode-store` via a second clientside callback. The radio value is kept in sync whenever `view-mode-store` changes.

---

## Zoom-Level Gate

The Aladin view is available once the standard map is zoomed in to `[view] aladin_enter_fov` degrees (default 0.25°) or less, measured on the sky: the larger of the RA span × cos(Dec) and the Dec span. How many clusters are in view does not matter; an empty patch of sky works too.

The clientside overlay callback in `callbacks/ui_callbacks.py` runs on every `relayoutData` (zoom/pan) event and on figure updates. It:

- Sets `view-mode-aladin-btn.disabled` and the `"Aladin Sky"` option of `image-source-radio` from the zoom width.
- Shows the **zoom cue** (`#aladin-zoom-cue`, centred above the plot):
  - hidden while the map is wider than 4 × `aladin_enter_fov`;
  - "View 0.62° · zoom to 0.25° for Aladin view" with a bar that fills as the map narrows;
  - "★ Aladin view available · click to open" at the threshold; clicking it opens the Aladin view.
- Builds the Aladin overlay data (clusters, CATRED, catalogs, masks, members within 2 × the view width) and the viewport Aladin opens on: the same centre and width as the map.

**Why a zoom level?** Aladin opens on the map's own centre and width, so every marker appears where it was on the map and the user keeps their bearings. The old "exactly one cluster" rule blocked crowded areas and empty sky.

## Right-Click Cluster Menu

Right-clicking a cluster marker on the standard map opens a menu (`ui/cluster_context_menu.js`, inlined into the page by `src/cluster_dash_app.py`):

1. **Zoom to cluster** — selects the cluster as a left click does (details panel and yellow box; the point goes to `cluster-plot.clickData`), then centres the map on it at the `aladin_enter_fov` width, so the Aladin view becomes available. The zoom is `window.cvFocusCluster(ra, dec[, fov])`, reusable by other features.
2. **Copy RA, Dec** — copies `RA, Dec` in degrees (6 decimals).
3. **Tag cluster ▸** Good / Bad / Dubious / Remove tag — the tags of the cluster panel; the current tag is ticked. The choice goes to the `cluster-context-tag` store, read by the tagging callback in `callbacks/cluster_modal_callbacks.py`.

Right-clicking anywhere else shows the browser's own menu. Escape, a click outside or the mouse wheel closes the menu.

## Browsing Clusters in the Aladin View

The header's **Browse** switch (next to the view buttons) opens a table of the filtered clusters below the view. It stays open in the Aladin view, so you can go through the clusters without leaving Aladin. A row, ◀ / ▶ or `j` / `l` runs `window.cvBrowseFocus(ra, dec, viewMode)` (`ui/cluster_context_menu.js`):

1. **Aladin moves at once**: `gotoRaDec(ra, dec)`, then `setFov` to `aladin_enter_fov`.
2. **The hidden standard map moves too** (`window.cvFocusCluster`). The overlay callback then rebuilds the Aladin markers (clusters, CATRED, catalogs within 2 × the view width) around the new position.
3. **The cluster is selected** as with a left click: its details open in the cluster panel.

From the Standard map, the same step zooms the map to `aladin_enter_fov`, so the Aladin view becomes available. See [BROWSE_MODE_GUIDE.md](BROWSE_MODE_GUIDE.md).

---

## Available Sky Surveys

The survey is selected from a `dcc.Dropdown` with id `aladin-survey-dropdown` (visible only in Aladin mode). Changing the dropdown calls a clientside callback that calls `window._aladinInstance.setImageSurvey(survey)` immediately, without a server round-trip.

| Label | HiPS ID | Notes |
|---|---|---|
| DESI Legacy DR10 | `CDS/P/DESI-Legacy-Surveys/DR10/color` | Default. Legacy Surveys DR10 colour composite. |
| Euclid VIS Q1 | `CDS/P/Euclid/Q1/VIS` | Euclid Q1 visible-band imaging; Q1 footprint only. |
| Euclid Q1 (color) | `CDS/P/Euclid/Q1/color` | Euclid Q1 colour composite; Q1 footprint only. |
| PanSTARRS DR1 (Color) | `CDS/P/PanSTARRS/DR1/color-z-zg-g` | Pan-STARRS colour composite (Dec > −30°). |
| Euclid MER colour (local) | `/hips/rgb` | Shown only when `[paths] color_hips` points to an existing HiPS. Built from local MER mosaics, see [Local Euclid MER colour HiPS](#local-euclid-mer-colour-hips). |

Values starting with `/` are HiPS served by the app itself; the clientside code turns them into absolute URLs (`window.location.origin + value`) before calling `setImageSurvey`.

The survey value is also included in the overlay JSON pushed to `aladin-overlay-data-store`, so the correct survey is applied when the viewer first initializes (not just when the dropdown changes post-init).

---

## Local Euclid MER colour HiPS

The public Euclid HiPS cover Q1 only. For DR1/IDR tiles, build a colour HiPS from the local MER mosaics (`[paths] mosaic_dir`) on the cluster. [COLOR_HIPS_PIPELINE.md](COLOR_HIPS_PIPELINE.md) describes every step, the Slurm batching, timings and how to read the hipsgen logs. In short:

```bash
cd cluster_visualization/scripts

# 1. One colour PNG per MER tile (Lupton asinh with fixed cuts, so tiles match). ~10 GB memory per tile.
python make_mer_color_tiles.py --config ../../config.ini --all --preset nisp --out /path/color_tiles

# 2. Cut each tile into 5x5 pieces, which hipsgen decodes much faster than whole tiles.
python split_color_tiles.py --input /path/color_tiles --out /path/color_tiles_pieces --preset nisp --all --workers 8

# 3. One HiPS from the pieces (needs java and Aladin.jar). For DR1, run in batches, one job each:
python generate_color_hips.py --input /path/color_tiles_pieces --preset nisp --output /path/hips_rgb \
    --xmx 16g --batch-size 5000 --batch 0     # then --batch 1, 2, ...
```

Then set `color_hips = /path/hips_rgb` in `[paths]` and restart the app: "Euclid MER colour (local)" appears in the survey dropdown and is selected by default and the tiles are served from `/hips/rgb/`.

| Preset | Red / Green / Blue | Notes |
|---|---|---|
| `nisp` (default) | NIR-H / NIR-J / NIR-Y | Same PSF in all bands, clean colours; ~0.5″ resolution. |
| `vis-lum` | colour from `nisp`, brightness from VIS | VIS sharpness with NISP colours. |
| `hjvis` | NIR-H / NIR-J / VIS | VIS is sharper than NIR, so bright cores look blue with red halos. |

Notes:

- Colours use `astropy.visualization.make_lupton_rgb` with fixed parameters (`stretch=10, Q=6, minimum=-1`, weights 1/1/1.5, saturation ×1.3, taken from M. Kluge's cluster-inspector cutouts). There are no per-tile percentiles, so adjacent tiles have the same brightness and colour and the HiPS has no seams.
- VIS is in ADU/s and NIR in e⁻/s; VIS is rescaled to NIR-H units from the `MAGZERO` keywords, or with `--vis-scale` when they are missing.
- Pixels with no data in any band are transparent, so the layer can sit over another survey.
- Each PNG carries its WCS: a `FITS_HEADER` text chunk (read with `make_mer_color_tiles.read_png_header`) and AVM tags when `pyavm` is installed. hipsgen reads the WCS from that chunk. The `.hhh` file next to it holds the same header; it is not given to hipsgen, which would index it as a second copy of the image.
- `*_lowres.png` (10× smaller, own WCS) is written for the standard view.

### Colour tiles in the standard view

Set `color_tiles = /path/color_tiles` (the `--out` folder of `make_mer_color_tiles.py`) in `[paths]` and restart. In the mosaic controls, the provider list then has "Local MER colour (PNG)"; the source list holds the presets found in that folder. Rendering mosaics with this provider draws `EUC_MER_COLOR-<PRESET>_TILE<id>_lowres.png` for each MER tile in view, placed by the WCS stored in the PNG and transparent where there is no data. Tiles without a colour PNG are skipped with a warning in the log.
- Disk: about 0.3–0.5 GB of PNG HiPS tiles per MER tile.

---

## SNR and Redshift Filter Pass-Through

The overlay is built in the browser from the figure's own traces, so it always holds the clusters drawn on the standard map. The SNR and redshift sliders act on that map (on **Apply filters**), and Aladin follows it.

Only markers within a circle of radius `2 × FOV` around the viewport centre are passed to Aladin.

---

## Skeleton Loading UX

A dark shimmer overlay (`id="aladin-skeleton"`, CSS class `aladin-skeleton-overlay`) covers `#aladin-div` while the viewer is initializing. It contains three animated circles of decreasing size (`.skeleton-star`) and a label "Loading sky view...".

The animation is defined in `cluster_visualization/ui/enhanced_styles.css`:

```css
.skeleton-star {
    background: linear-gradient(90deg, #1a1a3a 25%, #2a2a5a 50%, #1a1a3a 75%);
    background-size: 200% 100%;
    animation: shimmer 1.5s infinite;
}
```

**When the skeleton appears:** A clientside callback watching `view-mode-store` sets `aladin-skeleton.style.display = 'flex'` immediately when the mode switches to `'aladin'`. This gives visual feedback before the CDN scripts finish loading.

**When the skeleton hides:** Inside the JS `setupCatalogs` function, as soon as `A.aladin()` has returned and the viewer is positioned, the code runs:

```javascript
var sk = document.getElementById('aladin-skeleton');
if (sk) sk.style.display = 'none';
```

The skeleton disappears at the moment the viewer is ready to show tiles, even before all catalog sources have been added (those are injected on the next animation frame via `requestAnimationFrame`).

---

## Clientside JS Architecture

### CDN lazy-load

Aladin Lite v3 is loaded from the CDS CDN on the first call to the JS bridge callback:

```
https://aladin.cds.unistra.fr/AladinLite/api/v3/latest/aladin.min.css
https://aladin.cds.unistra.fr/AladinLite/api/v3/latest/aladin.js
```

The bridge checks for `document.getElementById('aladin-css')` and `document.getElementById('aladin-js')` before creating `<link>` and `<script>` tags. If the script tag is being freshly added, the bridge defers `doAladinInit()` to the `script.onload` handler and returns `no_update` to Dash. On subsequent calls (script already loaded), `doAladinInit()` is called synchronously.

A preload `dcc.Interval` (`id="aladin-preload-interval"`, interval 3 000 ms, `max_intervals=1`) is defined in the layout for future use as a background pre-init trigger. It is created with `disabled=True` and is not wired to the view-mode-store callback, so it does not fire automatically in the current implementation.

### Viewer initialization

`A.aladin('#aladin-div', {...})` is called only after the `#aladin-div` element has a non-zero layout size. A `tryInit()` retry loop polls `divEl.offsetWidth` every 50 ms (up to 40 attempts, i.e. 2 seconds) to handle the case where the container is still hidden or animating into view. Once created, the instance is stored at `window._aladinInstance`.

Options passed at init time:

```javascript
{
    target: ra + ' ' + dec,
    fov: fov,
    survey: survey,
    cooFrame: 'J2000',
    showReticle: false,
    showZoomControl: false,
    showLayersControl: true,
    showFrame: false,
    showGotoControl: false,
    showShareControl: false,
    showProjectionControl: false
}
```

On subsequent mode switches (when `window._aladinInstance` already exists), the bridge calls `gotoRaDec`, `setFov`, and `setImageSurvey` on the existing instance instead of creating a new one.

### Catalog overlays

After init, `setupCatalogs(aladin)` is called. It:

1. Calls `aladin.removeLayers()` to clear stale overlays from previous data pushes.
2. Hides the skeleton overlay.
3. Creates one `A.catalog()` per layer: PZWAV and AMICO clusters, unmerged clusters, CATRED, each galaxy catalog and its matches, members (two layers, "Members ZP" and "Members RS", with the ZP vs. RS filter), and the selected cluster (on top).
4. Gives each source a canvas drawn by `window.cvMarkerStyle.draw` (`ui/marker_style.js`).

**Markers look the same in both views.** The Plotly trace (`trace.marker`) is the only place where size, colour and shape are defined; the overlay callback reads them point by point, including CL-tile colours and Kron-radius sizes. The white outline and the yellow halo near CATRED data are drawn into the cluster's own canvas, so they cannot be clicked separately. Traces hidden on the map are left out.

**Live updates.** While Aladin is open, a change of the figure (a new colour or size, CATRED or members loaded, another selected cluster) redraws the markers without moving the Aladin view. The view is recentred only when the standard map's own view changes or Aladin is opened again.

**ZP vs. RS members.** Hovering a member greys the other set, as on the standard map. The bridge gives each of these sources a second, grey canvas and passes Aladin's `objectHovered` / `objectHoveredStop` events to `window.cvMemberCompare` (`ui/member_compare.js`), which swaps the canvases without rebuilding the layers. A redraw of the markers starts again with both sets in colour.

To add a marker symbol, add its shape to `trace()` in `ui/marker_style.js`; unknown symbols are drawn as circles.

The data in `aladin-overlay-data-store` has this shape (`s` is the point's index in `styles`):

```json
{
    "layers": [{
        "name": "AMICO Clusters",
        "color": "tomato",
        "styles": [{
            "style": {"symbol": "cross-thin", "size": 10, "fill": null, "stroke": "tomato", "width": 2, "opacity": 1},
            "under": []
        }],
        "pts": [{"ra": 180.0, "dec": 0.0, "name": "ID 12", "s": 0}]
    }],
    "viewport": {"ra": 180.0, "dec": 0.0, "fov": 0.25, "fov_w": 0.25, "fov_h": 0.2},
    "survey":   "P/DESI-Legacy-Surveys/DR10/color"
}
```

### HEALPix detection mask

The HEALPix detection mask is added as a HiPS overlay image layer (no server-side data transfer):

```javascript
var maskHips = inst.createImageSurvey(
    'mask_detcl', 'Detection Mask',
    'https://erass-cluster-inspector.com/euclid/hips/mask_detcl/',
    'equatorial', 5, {imgFormat: 'png'}
);
inst.setOverlayImageLayer(maskHips, 'mask_detcl');
window._aladinMaskLayer.setOpacity(0.3);
```

Errors from this block are caught and logged as warnings; a missing mask does not prevent the viewer from loading.

### Click bridge

When the user clicks on a catalog source in Aladin, the `objectsSelected` event stores click data at `window._aladinPendingClick`. A `dcc.Interval` (`id="aladin-click-poll-interval"`, 500 ms, enabled only in Aladin mode) polls this variable via a clientside callback and forwards it to `aladin-click-store` for downstream server-side handling.

---

## Troubleshooting

### CDN blocked — no sky imagery or blank viewer

**Symptom:** The skeleton never disappears, or the viewer loads but shows a black/empty canvas with no sky tiles.

**Cause:** The Aladin Lite JS/CSS is fetched from `aladin.cds.unistra.fr` at runtime. If the EuclidClusterViz server runs in an air-gapped environment or behind a firewall that blocks outbound HTTPS to that host, the script tag will fail silently and `A` will remain undefined.

**Diagnosis:** Open the browser developer console. Look for network errors on requests to `aladin.cds.unistra.fr`, or a JS error such as `ReferenceError: A is not defined`.

**Workaround:** Download the Aladin Lite v3 bundle (`aladin.js` and `aladin.min.css`) and serve them from a local HTTP server or from the Dash `assets/` folder. Update the `href` and `src` strings in `_setup_view_mode_callbacks` inside `cluster_visualization/callbacks/ui_callbacks.py` to point to your local paths.

### Skeleton stuck — JS loaded but viewer blank

**Symptom:** The shimmer animation plays indefinitely; the skeleton never hides. The browser console shows no network errors.

**Cause:** This can happen if:

- `#aladin-div` is still hidden or has zero dimensions when `tryInit()` runs. The retry loop polls for 2 seconds; if the CSS transition takes longer the loop exits without calling `A.aladin()`.
- `A.init` (the Aladin v3 async-init promise) rejected.

**Diagnosis:** In the console, run `window._aladinInstance`. If `undefined`, initialization never completed. Check for `[Aladin] A.init failed:` in the console.

**Fix:** Manually call `document.getElementById('aladin-skeleton').style.display = 'none'` to dismiss the skeleton, then check whether a fresh page reload resolves the issue. If the `#aladin-div` size is the culprit (e.g. a CSS animation conflict), increase the retry limit by changing the hardcoded `40` in `if (attempts++ < 40)` inside the `tryInit` function in `_setup_view_mode_callbacks`.

### Catalog markers not showing

**Symptom:** The sky view loads and shows imagery correctly, but no cluster or CATRED markers appear.

**Cause:** The overlay holds only what the standard map shows within 2 × the view width. Layers hidden in the legend, or data not loaded there, do not appear in Aladin either.

**Diagnosis:** Switch to the standard view and check that the markers are there. If they are, look for `[aladin-bridge]` lines in the server log and for errors in the browser console: `window.cvMarkerStyle` must be defined (the script `ui/marker_style.js` is inlined into the page at startup; a warning is logged if it cannot be read).
