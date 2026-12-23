# Cluster Analysis Tab - Feature Guide

## Overview

The Cluster Analysis tab provides dedicated tools for in-depth analysis of individual clusters. This tab allows you to generate cutouts, view high-resolution catalog data, and visualize coverage information centered on selected clusters.

## Quick Start

1. **Select a Cluster**: Click any cluster point in the main visualization plot
2. **Switch to Cluster Analysis Tab**: Click the "Cluster Analysis" tab
3. **View Cluster Information**: Selected cluster details appear at the top
4. **Choose Analysis Type**: Use one of three analysis tools (cutout, CATRED box, or mask)
5. **Configure Parameters**: Click the action button to expand options
6. **Generate Visualization**: Click the action button again to create the overlay
7. **Manage Traces**: Use Hide/Show and Clear buttons to control visibility

## Features

### 1. **Mosaic Cutouts**

Generate MER mosaic image cutouts centered on the selected cluster.

#### **How to Use**
1. Select a cluster in the main plot
2. In the **Cluster Tools** tab, open **Image cutout**
3. Configure parameters:
   - **Size**: Cutout size in arcminutes (default: 2.0)
   - **Opacity**: Image transparency 0.0-1.0 (default: 1.0)
   - **Colour scale**: viridis, gray or plasma
4. Click **Generate cutout** to create the overlay
5. Use **Hide**/**Show** to toggle visibility and **Clear** to remove the cutouts

**Live styling**: once a cutout is on the map, changing **Opacity** or **Colour
scale** restyles it immediately in the browser, without a server request or a new
cutout. Hide/Show and Clear also run in the browser.

#### **Use Cases**
- Visual inspection of cluster environments
- Identifying optical counterparts
- Assessing image quality in cluster regions
- Comparing multiple clusters by generating sequential cutouts

#### **Technical Notes**
- Cutouts are `go.Heatmap` traces cut from the local MER mosaic FITS at the cluster position
- Traces are named `MER-Mosaic cutout #<n>` for identification
- Opacity, colour scale and Hide/Show are clientside callbacks in
  `ClusterModalCallbacks._setup_trace_management_callbacks`; Plotly.js lacks some
  of the offered scale names, so they are sent as explicit colour lists
- The cutout lines up with CATRED and with the sidebar's whole-tile mosaic (the
  tile image is resampled onto an RA/Dec grid; see
  [MOSAIC_RENDERING_UPGRADE.md](MOSAIC_RENDERING_UPGRADE.md))
- Cutouts persist across algorithm switches and data updates

### 2. **CATRED Box Views**

Load high-resolution catalog data (CATRED) in a box around the selected cluster.

#### **How to Use**
1. Select a cluster in the main plot
2. In Cluster Analysis tab, find the "CATRED Box View" section
3. Click "View CATRED Box" to expand options
4. Configure parameters:
   - **Box Size**: Area size in degrees (default: 0.1°)
   - **Redshift Bin Width**: z-space tolerance (default: 0.05)
   - **Mask Threshold**: Effective coverage minimum (default: 0.05)
   - **Magnitude Limit**: Maximum VIS magnitude (default: 25.0)
   - **Marker Size Mode**: Constant or KRON_RADIUS-based
   - **Marker Size**: Size in pixels (default: 3)
   - **Marker Color**: Choose color for catalog points
5. Click "View CATRED Box" to load the data
6. Use "Hide CATRED Boxes"/"Show CATRED Boxes" to toggle visibility
7. Use "Clear All CATRED Boxes" to remove all box traces

#### **Use Cases**
- Detailed photometric analysis around clusters
- Galaxy population studies in cluster regions
- Photometric redshift distribution analysis
- Cross-matching with cluster member candidates

#### **Technical Notes**
- CATRED data is loaded from HEALPix-based catalog files
- Masked mode applies effective coverage thresholding
- Traces are named 'CATRED {mode} - Boxed' for identification
- Click individual CATRED points to view PHZ probability distributions
- Box galaxies in view are counted as "CATRED box" in the PHZ Analysis →
  **Galaxy z** histogram
- Data persists across zoom/pan operations

### 3. **Mask Cutouts**

Show the HEALPix survey mask in a box around the selected cluster. The cutout is
built by the **same mechanism as the sidebar's viewport mask** (Mask section →
"Load Healpix mask for this view"), only over a small box instead of the view.

#### **How to Use**
1. Select a cluster in the main plot
2. In the **Cluster Tools** tab, open **Healpix mask cutout**
3. Configure parameters:
   - **Size**: Box size in arcminutes (default: 2.0); the box is size × size
     around the cluster
   - **Opacity**: Mask transparency 0.0-1.0 (default: 0.3)
   - **Mask type** and **Show inverted** come from the sidebar's **Mask**
     section (Corrected Mask / Eff. Coverage Mask; inverted shows uncovered sky)
4. Click **Generate mask cutout** to create the overlay; generating again replaces it
5. Use **Hide**/**Show** to toggle visibility and **Clear** to remove it

#### **Use Cases**
- Assessing survey coverage quality in cluster regions
- Identifying edge effects or coverage gaps
- Understanding completeness for cluster member detection
- Comparing coverage across different clusters

#### **Technical Notes**
- Displays HEALPix pixels (NSIDE=16384, NESTED) with the sidebar mask's look:
  white fill whose alpha follows the weight, plus a Greys colour bar
- Built by `MOSAICHandler.mask_overlay_traces_for_box`, the same function the
  sidebar uses; `create_mask_overlay_cutout_trace` only computes the box
  (Dec ± size/120°, RA widened by 1/cos Dec)
- No MER mosaic FITS is loaded, and clusters near MER tile edges work (the
  Eff. Coverage mask loops over every tile the box touches)
- **Separate layer**: every cutout trace name starts with `Cutout `
  (`CUTOUT_MASK_PREFIX` in `trace_registry.py`), e.g. `Cutout Mask overlay bin 3`,
  `Cutout Mask Colorbar`. The modal's Hide/Clear only touch these; the sidebar's
  Hide/Delete/opacity only touch the viewport mask; re-rendering the viewport
  mask keeps the cutout
- Shown in Aladin view too (`Cutout Mask aladin moc` carries the pixel IDs)

## Workflow Best Practices

### **Single Cluster Deep Dive**
1. Select cluster of interest
2. Generate mosaic cutout for visual context
3. Load CATRED box for photometric analysis
4. Generate mask cutout to check coverage
5. Click CATRED points to view PHZ distributions
6. Open PHZ Analysis → **Galaxy z** to compare the PHZ_MEDIAN distribution in
   view with the cluster's Z_CLUSTER
7. Use trace management to show/hide layers as needed

### **Comparative Analysis**
1. Select first cluster, generate all three analysis types
2. Hide all traces to clean view
3. Select second cluster, generate analysis types
4. Toggle visibility to compare clusters side-by-side
5. Clear traces when finished to start fresh

### **Performance-Conscious Analysis**
1. Start with single analysis type (e.g., cutout only)
2. Verify results before adding more overlays
3. Use smaller box/cutout sizes for faster loading
4. Clear traces regularly to maintain performance
5. Use hide/show instead of regenerating when possible

## Smart UI Features

### **Mutual Exclusivity**
- Only one options section (cutout/CATRED box/mask) expands at a time
- Click any action button to collapse others automatically
- Cleaner interface with focused parameter controls

### **Parameter Synchronization**
- Main sidebar and Cluster Analysis tab share parameter values
- Changes in one location update the other
- Consistent analysis settings across the application

### **Automatic Button Management**
- Trace management buttons (Hide/Clear) enable when traces exist
- Buttons disable when no traces are present
- Hide button text toggles between "Hide" and "Show"
- Clear indication of available actions

### **Button Placement**
- Trace management controls directly below action buttons
- Intuitive workflow: Generate → Manage → Clear
- No need to hunt for controls in separate sections

## Technical Implementation

### **Trace Naming Conventions**
- **Mosaic cutouts**: `'MER-Mosaic cutout #<n>'`
- **CATRED boxes**: `'CATRED {masked/unmasked} - Boxed'`
- **Mask cutouts**: viewport-mask names with a `'Cutout '` prefix
  (`'Cutout Mask overlay bin <i>'`, `'Cutout Inverted mask overlay bin <i>'`,
  `'Cutout Mask aladin moc'`, `'Cutout Mask Colorbar'`)

### **Trace Preservation**
All cluster analysis traces are preserved during:
- Algorithm switching (PZWAV ↔ AMICO ↔ BOTH)
- SNR/redshift filtering
- Global CATRED rendering/clearing
- Global mosaic/mask overlay operations
- Zoom/pan operations

### **Layer Ordering**
Cluster analysis traces render in proper order:
```
Bottom → Top:
1. Global mosaics
2. Global masks
3. Mosaic cutouts (cluster-centered)
4. Mask cutouts (cluster-centered)
5. Global CATRED
6. CATRED boxes (cluster-centered)
7. Clusters
```

### **Callback Architecture**
- Independent callbacks for each trace type
- Non-interfering with main plot updates
- Efficient state management using Dash patterns
- Client-side filtering compatibility

## Troubleshooting

### **No Cluster Selected**
**Issue**: Action buttons show "No cluster selected"
**Solution**: Click a cluster point in the main visualization plot

### **Empty Cutouts/Boxes**
**Issue**: Generated overlay shows no data
**Possible Causes**:
- Cluster outside available mosaic/CATRED coverage
- Box size too small (increase size parameter)
- Magnitude limit too restrictive (increase limit)
- Mask threshold too high (decrease threshold)

### **Slow Generation**
**Issue**: Cutout/box generation takes long time
**Solutions**:
- Reduce box/cutout size
- Increase mask threshold to filter more data
- Decrease magnitude limit for fewer objects
- Clear existing traces before generating new ones

### **Traces Not Visible**
**Issue**: Generated traces don't appear
**Check**:
- Opacity setting (should be > 0)
- Trace visibility (use Show button)
- Zoom level (may need to zoom to cluster region)
- Layer ordering (traces may be behind others)

### **Button States Not Updating**
**Issue**: Hide/Clear buttons remain disabled
**Solution**: 
- Generate at least one trace first
- Check browser console for errors
- Refresh page if state becomes inconsistent

## Integration with Other Features

### **PHZ Analysis**
- The PHZ Analysis tab has three sub-tabs: **CATRED source**, **Galaxy z** and
  **Cluster data**
- Click CATRED box points to view photometric redshift PDFs; the click opens the
  CATRED source sub-tab
- PHZ plot updates automatically with point information
- Uses `pointNumber` for accurate point identification
- Works for global CATRED, CATRED box and Members traces, including after
  members are loaded (the click data is looked up in whichever store holds the
  clicked trace)
- Clicks on cluster markers open the cluster details only; they do not switch
  to the p(z) tab
- After a render that resets the p(z) plot, the panel moves to Cluster data only
  if the CATRED source sub-tab was open; Galaxy z or Cluster data stays open
- **Galaxy z** sub-tab: a histogram of PHZ_MEDIAN for the galaxies on the map in
  the current view, one set each for "CATRED MER tiles", "CATRED box" and
  "Members (ID n)", with a dashed red line at the selected cluster's Z_CLUSTER.
  "Bins:" slider (10–100, default 40) and "Log y" switch. It follows pan/zoom,
  legend toggles and new renders, and is computed in the browser. See
  [GALAXY_Z_HISTOGRAM_GUIDE.md](GALAXY_Z_HISTOGRAM_GUIDE.md)
- Hovering a member marker shows its PHZ_MEDIAN next to PMEM ZP / PMEM RS. The
  members filter (PMEM / magnitude / radius) keeps each member's PHZ_MEDIAN, so
  the members histogram matches the filtered markers

### **Comparing ZP and RS Members**
- In **Cluster members → Membership probability (PMEM)**, choose **ZP vs. RS**, set
  "Keep members with PMEM above" and press "Show members" or "Apply member filters"
- Both sets are drawn at the same threshold: `PMEM_ZP` above it as wide orange
  diamonds, `PMEM_RS` above it as tall blue diamonds (the colours of the radius
  circles). A galaxy in both sets has both markers
- The magnitude and radius filters, if on, cut both sets equally. The marker size
  applies to both; the marker colour is not used
- The panel lists the ZP and RS counts, how many are in both, and how many are in
  one only
- Hovering a member highlights its set and greys the other; both colours return
  when the pointer is on no member. A galaxy in both sets does not
  change the highlight. Hovering the ZP or RS count in the panel highlights that set
- The highlight is for the standard view (`ui/member_compare.js`); Aladin shows both
  sets in their own colours

### **Main Plot Filtering**
- SNR and redshift filters apply to cluster selection
- Filtered clusters remain selectable for analysis
- Analysis operates on raw data regardless of filters

### **Global Overlays**
- Cluster analysis traces independent from global controls
- Global mosaic/mask rendering doesn't affect analysis traces
- Can combine global and cluster-specific views
- Independent opacity controls for each layer type

## Advanced Usage

### **Multiple Cluster Comparison**
```
Workflow:
1. Select cluster A → Generate cutout
2. Select cluster B → Generate cutout
3. Select cluster C → Generate cutout
4. Toggle visibility to compare environments
5. Use "Clear All Cutouts" to start fresh
```

### **Coverage Quality Assessment**
```
Workflow:
1. Select cluster → Generate mask cutout
2. Note coverage values in region
3. Generate CATRED box with appropriate threshold
4. Verify data quality matches coverage
5. Document coverage for cluster analysis
```

### **Photometric Analysis Pipeline**
```
Workflow:
1. Select cluster → Generate CATRED box
2. Set narrow redshift bin (e.g., 0.02)
3. Apply strict magnitude limit (e.g., 23.0)
4. Click individual objects to check PHZ
5. Identify likely cluster members
6. Export analysis results
```

## Future Enhancements

Planned features for cluster analysis:
- Export cutouts as FITS files
- Save CATRED box data as catalogs
- Automated cluster member selection
- Cross-matching with external catalogs
- Statistical analysis of box populations
- Batch processing for multiple clusters

---

For more information, see:
- [Main README](https://github.com/virajnistane/EuclidClusterViz/blob/main/README.md) - Complete application documentation
- [USAGE.md](USAGE.md) - General usage guide
- [PHZ Analysis](https://github.com/virajnistane/EuclidClusterViz/blob/main/README.md#phz-photometric-redshift-analysis) - PHZ feature details
