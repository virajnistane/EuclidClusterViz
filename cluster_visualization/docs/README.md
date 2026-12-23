# ESA Euclid Mission: Cluster Detection Visualization

> **📌 Note:** This is the comprehensive technical documentation. For quick start and general usage instructions, see the main README: https://github.com/virajnistane/EuclidClusterViz/blob/main/README.md

An advanced interactive web-based visualization platform for astronomical cluster detection data from the ESA Euclid Mission. This sophisticated Dash application provides real-time analysis capabilities with comprehensive data integration, advanced filtering controls, interactive cluster analysis tools, and seamless remote access support.

## 📑 Table of Contents

- Quick Remote Access Setup
- Overview
- Environment Requirements
- Key Features
- Advanced Data Analysis
- Cluster Analysis Tools
- Professional UI Controls
- Enterprise Remote Access
- Performance Optimization
- View Modes
- Project Structure
- Quick Start
- Configuration
- Command-Line Options
- Feature Usage Guide
- Cluster Analysis Workflow
- PHZ Analysis
- Cluster Matching Visualization
- Globe Sky Overview
- Large Catalogs on the Sky Map
- HEALPix Mask Overlay
- Mosaic Image Background
- Layer Management
- Architecture & Technical Specifications
- Development Environment
- Advanced Capabilities & Data Analysis
- Performance & Scalability
- Troubleshooting & Support
- Enterprise Benefits & Comparison
- Recent Development Milestones
- Technical Specifications & Data Insights
- Additional Guides

---

## 🔗 Quick Remote Access Setup

The data is on the cluster, so the app runs there and you use it in the browser on your own computer.

**Easiest:** download [`clusterviz_connect.sh`](https://github.com/virajnistane/EuclidClusterViz/blob/main/cluster_visualization/scripts/clusterviz_connect.sh) and run `bash clusterviz_connect.sh` on your own computer. It asks for your username and a configuration file, and opens your browser. To start it with a click, double-click `EuclidClusterViz.command` (macOS), or run the script once with `--install` and use your applications menu (Linux). Or do the same by hand:

**1. Run one command on your own computer.** Replace `<username>` (twice) with your cluster login name:
```bash
ssh -t -L 8050:/tmp/clusterviz-<username>/app.sock <username>@cca.in2p3.fr "/sps/euclid/OU-LE3/CL/ial_workspace/workdir/utils_common/euclid_cluster_viz/launch_sif.sh"
```
It logs you in, connects the app to your computer and starts it. Nothing to install on the cluster.

**2. When the app says so, open** http://localhost:8050

Keep the terminal open while you use the app. `Ctrl+C`, or closing the terminal, stops it.

> `/sps/euclid/OU-LE3/CL/ial_workspace/workdir/utils_common/euclid_cluster_viz/` is where the Apptainer image `euclid_cluster_viz.sif` and `launch_sif.sh` are kept. On another cluster, change the address after `@` and this path.

### **From a clone of the repository** (developers)

Clone it once on the cluster:
```bash
git clone https://github.com/virajnistane/EuclidClusterViz.git ~/EuclidClusterViz
```
Then start the app from your own computer. The first start also creates the Python environment:
```bash
ssh -t -L 8050:/tmp/clusterviz-<username>/app.sock <username>@cca.in2p3.fr "cd ~/EuclidClusterViz && ./launch.sh"
```

### **How it works**

The app listens on a private socket file on the cluster, `/tmp/clusterviz-<username>/app.sock`, and `-L` connects port 8050 of your computer to it. The path contains your login name, so users never collide, and the folder is readable only by you. Starting the app again on the same node replaces your earlier one.

Already logged in without `-L`? Stop the app with `Ctrl+C` and run the command above on your own computer. A tunnel opened separately can land on a different login node, where the app is not running.

---

## 🌌 Overview

This tool provides a professional-grade visualization solution for Euclid cluster detection algorithms (PZWAV/AMICO) with integrated support for:
- **Interactive Cluster Analysis Tab** with cutout generation, CATRED box views, and mask overlays
- **High-resolution CATRED data** with masked HEALPix processing and PHZ analysis
- **Interactive mosaic imaging** with MER tile integration and trace management
- **Filtering** by SNR, redshift, richness and cluster-ID list, applied with one **Apply filters** action that patches only the cluster traces
- **Advanced UI controls** with dynamic visibility and responsive design
- **Professional remote access** with SSH tunnel monitoring and automation
- **Trace management** with hide/show and clear controls for all overlay types
- **Aladin Lite v3** embedded sky viewer with cluster catalog overlays and click bridge
- **ESA Sky** integration via view mode toggle for external sky survey cross-referencing

## 🔧 Environment Requirements

**Python requirement**: Python 3.14. If `uv` is missing, the setup script installs it in `$HOME/.local/bin` and uses it to download and manage Python 3.14.

**Required Setup**: Virtual environment with all dependencies

The app runs from a `uv`-managed virtual environment (`.venv`) that holds all dependencies:

```bash
# Set up virtual environment with all dependencies
./setup_venv.sh
source .venv/bin/activate
```

The virtual environment uses Python 3.14 managed by `uv`, independently of the EDEN-3.1 interpreter.

**Keeping the environment up to date**: every launch (`./launch.sh`, `make run`) runs `./setup_venv.sh --if-stale` first. It does nothing when `.venv` still matches `uv.lock` and `pyproject.toml` (a hash is stored in `.venv/.clusterviz-sync`), and re-syncs once after a pull that changed them. Extras installed earlier (dev, docs) are kept. Set `CLUSTERVIZ_NO_AUTOSYNC=1` to skip the check (e.g. on an offline node).

| Command | Effect |
|---------|--------|
| `./setup_venv.sh` | Create or update `.venv` (installs uv if needed) |
| `./setup_venv.sh --dev` / `--docs` / `--test` | Also install that extra (pytest/black/mypy, Sphinx, coverage) |
| `./setup_venv.sh --notebooks` | Also install matplotlib and ipykernel, for `notebooks/*.ipynb` |
| `./setup_venv.sh --no-extras` | Drop all extras |
| `./setup_venv.sh --recreate` | Delete `.venv` and rebuild it from scratch |
| `./setup_venv.sh --manifest` | Only rewrite the launcher's prefetch list (after large code changes) |

The same tasks are available through `make` (run `make` for the list):

| Target | Effect |
|--------|--------|
| `make setup` / `make setup-dev` | Create or update `.venv` (with dev tools) |
| `make run` / `make run-debug` | Launch the app (`ARGS="--config my.ini"` passes options) |
| `make test` | Run the test suite (installs the dev extra once) |
| `make docs` | Build the Sphinx docs into `cluster_visualization/docs/_build/html` |
| `make rebuild` | Delete `.venv` and rebuild it |
| `make clear-cache` | Delete `~/.cache/clusterviz*` |


**Note**: Besides the standard scientific stack, the application needs:
- `healpy` - HEALPix operations for masked CATRED data
- `dash` & `plotly` - Interactive web application framework
- `dash-bootstrap-components` - Enhanced UI components
- Plus: `shapely`, and other visualization dependencies

**Core Dependencies**: `astropy`, `plotly`, `pandas`, `numpy`, `shapely`, `healpy`, `dash`, `dash-bootstrap-components`

## 🎯 Key Features

### 🔬 **Advanced Data Analysis**
- **Algorithm Comparison**: Real-time switching between PZWAV, AMICO, and combined ("PZWAV and AMICO") catalogs
- **Cluster Matching**: Visual overlay showing matched PZWAV-AMICO cluster pairs with connecting ovals ("PZWAV and AMICO" only)
- **Interactive Cluster Analysis**: Dedicated tab with cutout generation, CATRED box views, and mask cutouts
- **Smart Filtering**: SNR, redshift and richness filters applied incrementally (cluster traces only) with preserved zoom states
- **CATRED Integration**: High-resolution masked data with effective coverage thresholding
- **Mosaic Visualization**: Dynamic MER tile mosaic loading with opacity controls
- **HEALPix Mask Overlay**: Effective coverage footprint visualization with configurable opacity
- **Globe Sky Overview**: Whole-sky view with filtered cluster density as HEALPix cells and CL-tile outlines; zooming in hands over to the 2-D map at the same place and back
- **Large Catalogs**: The sky map sends only the clusters around the current view and switches to a density map when the visible area holds too many
- **Browse Mode**: A header switch opens a sortable, paged table of every cluster that passes the applied filters (whole sky). Picking a row, ◀ / ▶ or `j` / `l` selects the cluster as a left click would and zooms to it in the current view. Rows are coloured by cluster tag, and the whole table exports to CSV ([guide](BROWSE_MODE_GUIDE.md))
- **External Catalogs**: Add any galaxy catalog (NED spec-z, Euclid spec-z, other surveys) or cluster catalog (SPT, Planck, ACT, eROSITA, redMaPPer…) from a path on the cluster by mapping its columns; galaxies get CATRED matches by OBJECT_ID or position and their spec-z on the p(z) plot; clusters are cross-matched with the Euclid clusters (radius and Δz/(1+z)), linked on the map and listed in the cluster card; a "with / without a match" cluster filter covers both ([guide](GALAXY_CATALOGS_GUIDE.md))
- **PHZ Analysis**: Interactive photometric redshift probability distribution plots with improved click detection; the Galaxy z sub-tab histograms the PHZ_MEDIAN of the CATRED galaxies and members in view, with the selected cluster's Z_CLUSTER as a dashed line ([guide](GALAXY_Z_HISTOGRAM_GUIDE.md))

### 🎨 **Cluster Analysis Tools**
- **Cutout Generation**: Create MER mosaic cutouts centered on selected clusters; opacity and colour scale restyle the cutout live in the browser
- **CATRED Box Views**: Load high-resolution catalog data in a box around clusters with customizable parameters
- **Mask Cutouts**: The sidebar's HEALPix mask over a size × size arcmin box around the cluster, using the sidebar's mask type and "Show inverted" setting; works near MER tile edges and is a separate layer with its own Hide/Clear
- **Trace Management**: Independent hide/show and clear controls for cutouts, CATRED boxes, and mask overlays
- **Parameter Synchronization**: Unified controls between sidebar and cluster analysis tab
- **Single-Section Expansion**: Only one options section visible at a time for cleaner interface

### 🖥️ **Professional UI Controls**
- **Tabbed Interface**: Separate tabs for main visualization and cluster analysis
- **Highlighted Section Headers**: Clear visual hierarchy with Bootstrap styling
- **Dynamic Visibility**: Context-aware control hiding/showing based on user selections
- **Algorithm-Based Toggle Control**: Matched-clusters switch enabled only when the algorithm is "PZWAV and AMICO"
- **Render Button State**: The main button reads "Render clusters" before the first render and "Re-render · <algorithm>" afterwards
- **Single Apply for Filters**: One sticky "Apply filters" button applies every filter; it lists what changed and pending controls show a "Not applied" tag
- **Responsive Design**: Sidebar is a fixed ~300–380 px column beside the plot on desktop and stacks above it below 992 px
- **Quiet Visual Style**: Neutral surfaces, one accent colour, flat sections, tabular numerals, visible focus rings and reduced-motion support
- **Intuitive Workflow**: Guided user experience with helpful tooltips and status indicators
- **Mosaic & Mask Management**: Separate controls for background images and HEALPix footprint overlays
- **Collapsible Sections**: Organized controls with expandable/collapsible cards
- **View Mode Toggle**: Switch between Standard (Plotly), Aladin Lite v3, and ESA Sky view modes directly from the header

### 🌐 **Enterprise Remote Access**
- **SSH Tunnel Monitoring**: Automatic detection and setup guidance for remote connections
- **Connection Validation**: Real-time feedback on tunnel status and user connectivity
- **Private per-user socket**: no port number to look up and no collisions between users
- **Production Ready**: Robust error handling and connection management

### ⚡ **Performance Optimization**
- **Incremental Filtering**: Apply filters rebuilds only the cluster traces in the main server process and patches them into the figure
- **Viewport Culling & Density Map**: Big catalogs are sent only around the view (with a margin so pans need no request); a density heatmap replaces markers when too many are visible
- **Light Marker Payload**: gzip/brotli responses, ID-only customdata and float32 positions (~10× less data per zoom/pan update)
- **Parquet Disk Cache**: Merged catalog, tile rows and members are cached as memory-mapped Parquet (pyarrow); pickle fallback without pyarrow
- **Members Catalog on Demand**: Loaded on the first Members click with only the needed columns, sorted for binary-search lookup and shared by all algorithms
- **Fast Cold Start**: While the app starts, the launcher reads the exact files it imports (a manifest written by `setup_venv.sh`) into the page cache in the background; default data preloads in the background once the port is open
- **Layered Rendering**: Optimized trace ordering (polygons → mosaics → mask overlays → CATRED → clusters)
- **Preserved State**: Zoom levels and filter settings maintained during updates
- **Efficient Caching**: Smart data caching with trace preservation for smooth interactions
- **Trace Preservation**: Mosaic and mask overlay traces retained across data updates
- **Color-coded tiles** for easy identification
- **Aspect ratio controls** for optimal viewing
- **Plot size adjustment** for different screen sizes
- **Responsive web interface** that works reliably across different browsers

## 🔭 View Modes

The application supports these view modes, selectable via the toggle buttons in the header (Standard / Globe / Aladin).

| Mode | Trigger | Description |
|------|---------|-------------|
| **Standard** | Default | Plotly-based interactive scatter plot with full filter/overlay controls |
| **Globe** | "Globe" button, or zooming the map out past `globe_enter_fov` | Orthographic whole-sky view: filtered cluster density as HEALPix cells and CL-tile outlines; zooming in hands over to the Standard map at the same place |
| **Aladin Lite v3** | "Aladin View" button (enabled once the map is zoomed in to `aladin_enter_fov`, 0.25° by default) | Embedded Aladin Lite v3 sky viewer (loaded from CDN) with cluster catalog overlays and a clientside JS click-bridge back to the Dash app |
| **ESA Sky** | Accessible via view mode toggle | External ESA Sky viewer embedded for cross-referencing with ESA survey data |

### Standard View
The default Plotly-based view. All sidebar controls (filtering, overlays, CATRED, mosaics) are fully active; filters take effect on **Apply filters**. This is the recommended mode for bulk exploration and cluster analysis.

### Aladin Lite v3 View
Aladin Lite v3 is lazy-loaded from CDN on first switch. The `#aladin-div` container is defined in `ui/aladin_view.py`; all clientside JavaScript for initialization, catalog overlays, and the click bridge is registered in `callbacks/ui_callbacks.py`. Cluster catalog data is passed via `aladin-overlay-data-store` and rendered as an overlay. Click events inside Aladin are bridged back to Dash through `aladin-click-store` polled at 500 ms intervals.

**Activation condition**: the "Aladin View" button is enabled once the main plot is zoomed in to `[view] aladin_enter_fov` (0.25° by default), with any number of clusters in view. A cue above the map shows how far there is to go; right-click a cluster > **Zoom to cluster** gets there in one step.

> See [`ALADIN_LITE_VIEW_GUIDE.md`](ALADIN_LITE_VIEW_GUIDE.md) for a full walkthrough.

### Browse Mode
Not a view of its own: the **Browse** switch next to the view buttons opens a table below the map in every view. The table lists the clusters that pass the applied filters over the whole sky; it is sorted and paged on the server (15 rows per page). Picking a row, ◀ / ▶ or `j` / `l` selects the cluster as a left click would and zooms to it. On the Standard map it zooms to `aladin_enter_fov`, in the Aladin view Aladin moves to the cluster, and in the Globe view the map opens on it.

> See [`BROWSE_MODE_GUIDE.md`](BROWSE_MODE_GUIDE.md).

### ESA Sky View
Provides access to ESA Sky survey imagery for cross-referencing cluster positions against ESA survey data. The header view mode toggle (`create_view_mode_toggle` in `ui/esasky_view.py`) manages switching between all view modes including the ESA Sky integration.

> See [`VIEW_MODE_SWITCHING_GUIDE.md`](VIEW_MODE_SWITCHING_GUIDE.md) for switching details.

## 📁 Project Structure

### **Modular Architecture**
```
cluster_visualization/
├── src/
│   ├── cluster_dash_app.py          # 🚀 Main application entry point
│   ├── config.py                    # ⚙️ Configuration management
│   ├── data/
│   │   ├── loader.py               # 📊 Data loading and caching
│   │   ├── catred_handler.py       # 🔬 CATRED data processing
│   │   └── mermosaic.py            # 🖼️ Mosaic image handling
│   └── visualization/
│       ├── traces.py               # 📈 Plotly trace creation
│       └── figures.py              # 🎨 Figure layout management
├── callbacks/
│   ├── main_plot.py                # 🎯 Core plotting callbacks
│   ├── catred_callbacks.py         # 🔬 CATRED-specific callbacks
│   ├── mosaic_callback.py          # 🖼️ Mosaic & mask overlay callbacks
│   ├── ui_callbacks.py             # 🎛️ UI control callbacks
│   ├── phz_callbacks.py            # 📊 PHZ analysis callbacks
│   └── cluster_modal_callbacks.py  # 🔍 Cluster analysis tab callbacks
├── ui/
│   ├── layout.py                   # 🖥️ Dash layout components
│   ├── aladin_view.py              # 🔭 Aladin Lite v3 viewer container
│   └── esasky_view.py              # 🌌 View mode toggle component (Standard / Aladin)
├── core/
│   └── app.py                      # 🏗️ Core application management
└── utils/
    ├── myutils.py                  # 🛠️ Utility functions
    └── colordefinitions.py         # 🎨 Color schemes
```

### **Launch Scripts & Configuration**
```
📁 Root Directory/
├── launch.sh                       # 🚀 Universal launcher (recommended)
├── setup_venv.sh                   # 🔧 Virtual environment setup
├── config.ini                      # ⚙️ Default configuration
├── config_local.ini                # 🔒 Personal config (gitignored)
├── requirements.txt                # 📦 Python dependencies
└── README.md                       # 📖 This documentation
```

## 🚀 Quick Start

### 1. **Environment Setup**
```bash
# Required: Set up and activate virtual environment
./setup_venv.sh
source .venv/bin/activate

# The setup script will install all required dependencies
```

### 2. **Launch Application**
```bash
# 🎯 Recommended: Universal launcher with auto-setup
./launch.sh

# 🔧 With custom configuration file
./launch.sh --config /path/to/custom_config.ini

# Alternative: Direct execution
python cluster_visualization/src/cluster_dash_app.py

# With custom config
python cluster_visualization/src/cluster_dash_app.py --config my_config.ini

# View all available options
python cluster_visualization/src/cluster_dash_app.py --help
```

**💡 Tip**: Use `--config` to quickly switch between different datasets or testing/production environments without modifying your default configuration.

### 3. **Application Interface**
The app opens with a tabbed interface:

#### **Main Visualization Tab**
The header toggle switches between **Standard View** (the 2-D sky map), **Globe** (whole-sky density overview) and **Aladin View** (enabled once the map is zoomed in to `aladin_enter_fov`, 0.25° by default).

The sidebar starts with the **Render clusters** button (later **Re-render · <algorithm>**), followed by collapsible sections:
- **Catalog**: Detection algorithm (PZWAV, AMICO, or PZWAV and AMICO), CL-tile information, unmerged clusters
- **Filters**: Redshift, SNR (only the selected algorithm's filter is shown), Richness (Off / ZP / RS with quality flags), Cluster-ID list upload with **Clear**, External catalogs (only clusters with, or without, a match in the chosen galaxy or cluster catalogs), and Show matched clusters (CAT-CL)
  - Each range filter shows the selected range against the data range with Min/Max number inputs synced to the slider
  - Filters take effect only when you press the sticky **Apply filters** button; it lists what changed and each pending control shows a **Not applied** tag
- **Mask**: High-res CATRED data and the HEALPix effective-coverage mask overlay
- **External catalogs**: Your own galaxy and cluster catalogs on the map, added from a file path with a column-mapping dialog; CATRED sources near the galaxies and Euclid counterparts of the clusters ([guide](GALAXY_CATALOGS_GUIDE.md))
- **Mosaic**: Background image overlays with opacity control
- **Display**: MER tiles, CL-tile (CORE) polygon fill, free aspect ratio — these update live, using the last-applied filters
- **Configuration**: Active catalog and tile data paths, GlueMatchCat file selector

#### **Cluster Analysis Tab**
Interactive cluster-specific analysis:
- 🎯 **Click-to-Select**: Click any cluster point on the main plot to select it
- 🔬 **Generate Cutouts**: Create MER mosaic cutouts around selected clusters
  - Configurable size (arcmin), opacity, and colour scale; opacity and colour scale restyle an existing cutout immediately
  - Hide/Show and Clear controls for trace management (all in the browser)
- 🔍 **CATRED Box Views**: Load high-resolution catalog data in a box
  - Box size, redshift bin width, mask threshold, magnitude limit
  - Marker size (constant or KRON radius) and color customization
  - Independent trace management controls
- 🗺️ **Mask Cutouts**: The sidebar's HEALPix mask over a box around the cluster
  - Configurable size (arcmin) and opacity; mask type and "Show inverted" follow the sidebar's Mask section
  - Separate layer with its own Hide/Show and Clear
- 📊 **Analysis Results**: Display analysis outcomes and statistics

## Configuration

The application uses an INI-based configuration system for easy customization. The configuration specifies all data paths and settings.

### Configuration Priority

The application loads configuration files in the following priority order:

1. **Custom config file** (if specified via `--config` argument)
2. **`config_local.ini`** (personal configuration, gitignored)
3. **`config.ini`** (default configuration, tracked in git)

### Quick Setup

1. **Automatic setup** (recommended):
   ```bash
   ./setup_config.sh
   ```
   This script will detect common paths and create a personalized `config_local.ini` file.

2. **Manual setup**:
   ```bash
   cp config_example.ini config_local.ini
   # Edit config_local.ini with your specific paths
   ```

3. **Test configuration**:
   ```bash
   python config.py
   
   # Or test with custom config
   python cluster_visualization/src/cluster_dash_app.py --config test_config.ini
   ```

### Using Custom Configuration Files

You can specify a custom configuration file when launching the application:

```bash
# Using root launcher (recommended)
./launch.sh --config /path/to/custom_config.ini

# Show help
./launch.sh --help

# Test dependencies
./launch.sh --test-dependencies

# Using scripts directory launcher
./cluster_visualization/scripts/launch.sh --config my_config.ini

# Using virtual environment script
./cluster_visualization/scripts/run_dash_app_venv.sh --config custom.ini

# Direct Python execution
python cluster_visualization/src/cluster_dash_app.py --config custom.ini

# Show all Python command-line options
python cluster_visualization/src/cluster_dash_app.py --help
```

**Benefits of custom config files:**
- 📁 **Multiple datasets**: Easily switch between different data directories
- 🧪 **Testing**: Use test datasets without modifying main configuration
- 👥 **Team sharing**: Share project-specific configs via version control
- 🔄 **Quick switching**: Rapidly change between production/development/test setups

### Configuration Files

- `config.ini` - Default configuration (tracked in git)
- `config_local.ini` - Your personal configuration (gitignored, takes precedence)
- `config_example.ini` - Example with common configuration patterns
- **Custom configs** - Any INI file can be specified via `--config` argument

### Key Configuration Sections

- **`[paths]`** - All data directories and file locations
- **`[files]`** - Specific file and directory names for each algorithm
- **`[view]`** - Sky map and globe: `cull_min_clusters`, `max_points_sent`, `density_threshold`, `nside_max`, `globe_max_cells`, `map_enter_fov`, `globe_enter_fov` (see the [Configuration Guide](CONFIGURATION_GUIDE.md))

Clear the on-disk caches (`~/.cache/clusterviz*`) with `./launch.sh --clear-cache` (clears and exits).

```bash
pip install -r requirements.txt
```

### Dependencies
- `plotly` - Interactive plotting library
- `pandas` - Data manipulation
- `numpy` - Numerical computations
- `astropy` - FITS file handling
- `shapely` - Geometric operations
- `healpy` - HEALPix operations for masked CATRED data
- `dash` - Web application framework
- `dash-bootstrap-components` - Enhanced UI components
- `diskcache` - Background callback task queue for progress reporting
- `pyarrow` - Parquet disk cache for catalogs (optional: without it the cache uses pickle)
- `flask-compress` (via `dash[compress]`) - gzip/brotli responses

Versions: Plotly 6.3 and Dash 2.18 (Plotly 6 sends numpy arrays to the browser as typed binary).

`matplotlib` is not a dependency of the app (colour scales come from Plotly). It is only needed by the notebooks: `./setup_venv.sh --notebooks`. Keep it out of the app's environment otherwise: when it is installed, `import healpy` also loads `matplotlib.pyplot`, which roughly doubles healpy's import time and is very slow on a cold node.

## 🎛️ Command-Line Options

The application supports several command-line arguments for flexible deployment:

### Available Options

```bash
./launch.sh [OPTIONS]

Options:
  --config FILE            Use custom configuration file
  --test-dependencies      Test all dependencies and exit
  --log-level LEVEL        Terminal log level: DEBUG, INFO (default), WARNING, ERROR
  --help, -h               Show help message

Direct Python execution:
  python cluster_visualization/src/cluster_dash_app.py [OPTIONS]
  
  Options:
    --config PATH    Path to custom configuration file (default: auto-detect config_local.ini or config.ini)
    --log-level LVL  Terminal log level: DEBUG, INFO (default), WARNING, ERROR
                     (default from $CLUSTERVIZ_LOG_LEVEL, else [logging] level in the
                     config file; also changeable in the sidebar Configuration section)
    --help           Show help message and exit
```

### Usage Examples

```bash
# Launch with default configuration
./launch.sh

# Show help message
./launch.sh --help

# Custom configuration file
./launch.sh --config /path/to/my_config.ini

# Test dependencies without launching
./launch.sh --test-dependencies

# Direct Python execution examples:
# Default configuration with local access
python cluster_visualization/src/cluster_dash_app.py

# Custom configuration file
python cluster_visualization/src/cluster_dash_app.py --config /path/to/my_config.ini
```

### When to Use Each Option

- **`--config`**: 
  - Testing with different datasets
  - Switching between production/development environments
  - Using team-specific configuration files
  - Running multiple instances with different data

- **`--test-dependencies`**:
  - Verify all required Python packages are installed
  - Check project structure and configuration files
  - Troubleshoot environment issues before launching

- **`--help`**:
  - View detailed usage information
  - See all available options and examples

## 🎮 Feature Usage Guide

### **Cluster Analysis Workflow**
To analyze a specific cluster in detail:

1. **Select a Cluster**: Click on any cluster point in the main visualization
2. **Open Cluster Analysis Tab**: Switch to the "Cluster Analysis" tab
3. **View Cluster Info**: See selected cluster's RA, Dec, Redshift, SNR details
4. **Choose Analysis Type**:
   - **Cutout**: Generate mosaic images centered on the cluster
   - **CATRED Box**: Load high-resolution catalog data around the cluster
   - **Mask Cutout**: Visualize coverage in the cluster region
5. **Configure Parameters**: Expand the options section by clicking the action button
6. **Generate**: Click the generate/view button to create the visualization
7. **Manage Traces**: Use Hide/Show and Clear buttons to control visibility

**Smart UI Features**:
- Only one options section expands at a time (cutout, CATRED box, or mask)
- Parameters sync between sidebar and cluster analysis tab
- Trace management buttons enable automatically when traces exist
- Hide button toggles between "Hide" and "Show" text

### **PHZ (Photometric Redshift) Analysis**
To view PHZ probability distributions:

1. **Click on a CATRED Point**: Click any CATRED data point (when CATRED data is rendered)
2. **View PHZ PDF Plot**: The PHZ-PDF panel updates showing the probability distribution
3. **Analyze Redshift**: 
   - Blue curve shows the probability distribution
   - Red dashed line indicates PHZ_MODE_1 (most probable redshift)
   - Green dotted line shows PHZ_MEDIAN
4. **Coordinate Matching**: Uses `pointNumber` from clickData for accurate point identification

**Technical Note**: PHZ callback uses `pointNumber` instead of `customdata` for reliable point indexing, as `customdata` may contain coverage values in masked mode. It finds the clicked trace's data in whichever store holds it, so CATRED clicks keep working after members are loaded. Clicks on cluster markers open the cluster details and leave the p(z) tab alone.

### **Cluster Matching Visualization**
To visualize matched PZWAV-AMICO cluster pairs:

1. **Select Both Algorithms**: In **Catalog**, set the algorithm dropdown to "PZWAV and AMICO" and render
2. **Enable Matching**: In **Filters**, the "Show matched clusters (CAT-CL)" switch becomes enabled automatically
3. **Zoom and Apply**: Zoom in, turn the switch on, then press **Apply filters** to draw green ovals connecting matched pairs in the current view
4. **Visual Indicators**:
   - 🟦 **Square markers**: PZWAV detected clusters
   - 🔷 **Diamond markers**: AMICO detected clusters  
   - 🟢 **Green ovals**: Visual connections between matched pairs
5. **Filter & Zoom**: After changing filters or zooming, press **Apply filters** (or **Re-render**) to redraw the ovals for the current view; the hint under the switch shows whether the view is small enough

**Note**: The matching switch is automatically disabled when using PZWAV or AMICO individually.

### **Globe Sky Overview**
A whole-sky view for orientation and wide catalogs:

1. **Open it**: Click **Globe** in the header, or zoom the 2-D map out past `globe_enter_fov` (default 15°)
2. **Read it**: Cells are HEALPix pixels coloured by the number of filtered clusters; CL-tile CORE outlines are drawn in a neutral colour; RA increases to the left as on the sky
3. **Zoom and rotate**: Cells get finer as you zoom (at most `globe_max_cells` are drawn); the server sends only aggregated counts, never individual clusters
4. **Hand over to the map**: Zooming in below `map_enter_fov` (default 8°) switches to the 2-D map at the same place
5. **Filters**: The globe is rebuilt after each **Render** and **Apply filters**

### **Large Catalogs on the Sky Map**
For catalogs with more than `cull_min_clusters` merged clusters (default 5000):

- Only the clusters in the view plus a margin are sent; pans inside the margin need no request, and zooming in never does
- When the visible area holds more than `density_threshold` clusters, a density heatmap replaces the markers until you zoom in
- An "Updating clusters…" pill and a thin bar show while new clusters load
- Tune all three in `config.ini` `[view]` (see the [Viewport Optimization guide](VIEWPORT_OPTIMIZATION.md))

### **HEALPix Mask Overlay**
To visualize the effective survey coverage:

1. **Zoom In**: Zoom to a region smaller than 2° × 2° (button becomes enabled)
2. **Choose the mask**: **Corrected Mask** (global combined mask, one pass) or **Eff. Coverage Mask** (per MER tile); **Show inverted** draws the uncovered sky instead
3. **Click "Load Healpix mask for this view"** in the **Mask** section
4. **Adjust Opacity**: The opacity slider restyles the mask live (0.1-1.0)
5. **Interpret the overlay**: White fill whose opacity follows the coverage weight (0.85–1.0), with a Greys colour bar
6. **Independent Control**: Mask overlay is independent of mosaic images and of the cluster's mask cutout

**Performance**: Eff. Coverage loads at most 5 tiles per view with a 30-second limit.

### **Mosaic Image Background**
To add astronomical background images:

1. **Enable Mosaic**: In the **Mosaic** section, activate the "Enable mosaic images" switch
2. **Zoom In**: Zoom to a region smaller than 2° × 2° 
3. **Click "Load mosaic for this view"**: Loads background images for visible tiles
4. **Adjust Opacity**: Use the mosaic opacity slider (0.0-1.0)
5. **Multiple Layers**: Mosaics and masks can be displayed simultaneously

**Default mosaic source**: `local_fits` (changed from `esa_sky` in a previous release). The `MOSAICHandler` in `src/mermosaic.py` sets `self.default_mosaic_provider = "local_fits"`, loading MER FITS tiles directly from the configured local path. ESA Sky cutouts are still available as a fallback source (see `FALLBACK_ESA_SOURCES` in `MOSAICHandler`).

**Alignment**: local MER tiles are resampled onto a regular RA/Dec grid before display, so the whole-tile image lines up with cluster cutouts and CATRED (a TAN tile is not a rectangle in RA/Dec; stretching it misplaced sources by up to ~10″ at the corners). Areas of the RA/Dec box outside the tile are transparent.

> See [`MOSAIC_RENDERING_UPGRADE.md`](MOSAIC_RENDERING_UPGRADE.md) for details on the rendering pipeline improvements.

### **Layer Management**
The application maintains proper layering automatically:

```
Bottom → Top Layer Order:
1. Tile Polygons (CORE/LEV1 boundaries)
2. Mosaic Images (background astronomy)
3. HEALPix Mask Overlay (coverage footprint)
4. Mosaic Cutouts (cluster-centered images)
5. Mask Cutouts (cluster-centered coverage)
6. CATRED Data Points (high-res catalog)
7. CATRED Box Data (cluster-centered catalog)
8. Cluster Markers & Matching Ovals (detections)
```

**Smart Preservation**: All overlay layers are retained when:
- Switching algorithms (PZWAV ↔ AMICO ↔ PZWAV and AMICO)
- Applying SNR/redshift filters
- Rendering/clearing CATRED data
- Zooming or panning the view

**Trace Management**: Independent controls for:
- Mosaic cutouts: Hide/Show and Clear buttons in Cluster Analysis tab
- CATRED boxes: Hide/Show and Clear buttons in Cluster Analysis tab
- Mask cutouts: Hide/Show and Clear buttons in Cluster Analysis tab (traces named `Cutout …`; sidebar mask controls leave them alone)
- Global mosaics: Controls in main sidebar
- Global masks: Controls in main sidebar
- Global CATRED: Controls in main sidebar

## 🏗️ Architecture & Technical Specifications

### **Modular System Design**
The application follows a sophisticated modular architecture enabling clean separation of concerns:

```text
# Core Application Architecture
ClusterVisualizationApp
├── DataLoader           # 📊 FITS/HDF5 data processing with caching
├── CATREDHandler       # 🗺️  HEALPix masked catalog integration  
├── MOSAICHandler       # 🖼️  Background image overlays and HEALPix mask visualization
├── TraceCreator        # 📈 Plotly trace generation and optimization
└── FigureManager       # 🎨 Layout composition and client-side callbacks
```

### **Configuration Management**
```python
# config.py - Centralized configuration system
DATA_DIRECTORIES = {
    'PZWAV': '/sps/euclid/OU-LE3/CL/ial_workspace/workdir/MergeDetCat/RR2_south/',
    'AMICO': '/sps/euclid/OU-LE3/CL/ial_workspace/workdir/RR2_downloads/',
    'CATRED': '/sps/euclid/OU-LE3/CL/ial_workspace/workdir/catred_data/',
    'MOSAIC': '/sps/euclid/OU-LE3/CL/ial_workspace/workdir/mosaic_images/'
}

UI_CONFIG = {
    'DEFAULT_ALGORITHM': 'PZWAV',
    'ASPECT_RATIO': 'free',
    'DEFAULT_SNR_THRESHOLD': 4.0,
    'CATRED_COVERAGE_THRESHOLD': 0.05,
    'TRACE_LAYER_ORDER': ['polygons', 'mosaics', 'mask_overlays', 'catred', 'clusters']
}
```

### **Performance Optimizations**
- **Incremental Filtering**: Filter changes patch only the cluster traces (`dash.Patch`), leaving polygons and overlays in the browser
- **Lazy Loading**: CATRED, MOSAIC, and HEALPix mask data loaded on-demand with progress indicators
- **Optimized Trace Layering**: Strategic rendering order (polygons → mosaics → mask overlays → CATRED → clusters)
- **Memory Management**: Efficient HEALPix processing with masked arrays (NSIDE=16384)
- **Smart Caching**: Intelligent data caching for algorithm switching and view changes
- **Trace Preservation**: Mosaic and mask overlay traces retained across CATRED/filter updates

### **Advanced Features**
- **SSH Tunnel Monitoring**: Automatic connection detection with real-time guidance
- **Dynamic UI Controls**: CATRED controls auto-hide/show based on switch state
- **Cluster Matching Visualization**: Oval shapes connecting matched PZWAV-AMICO cluster pairs ("PZWAV and AMICO")
- **HEALPix Mask Overlay**: Effective coverage footprint visualization with configurable opacity
- **PHZ PDF Integration**: Interactive photometric redshift probability plots
- **Responsive Layout**: Bootstrap-styled UI with highlighted section organization
- **Multi-algorithm Support**: Seamless PZWAV ↔ AMICO ↔ combined switching with data preservation
- **Trace Management**: Intelligent preservation of mosaic and mask overlay layers across updates

## 🛠️ Development Environment

### **Supported Deployments**

The application requires Python 3.14 or newer and runs from the `uv`-managed `.venv`. EDEN-3.1 activation is not required.

```bash
# Create and activate the environment (uv manages Python and dependencies)
./setup_venv.sh && source .venv/bin/activate

# Container Deployment (Future)
docker build -t euclid-cluster-viz .
```

### **Code Organization**
```
cluster_visualization/src/
├── cluster_dash_app.py     # 🎯 Main application entry point
├── callbacks/              # 📞 Modular callback system
│   ├── main_plot.py       #     Primary plot generation
│   ├── ui_callbacks.py    #     UI control management  
│   ├── catred_callbacks.py#     CATRED data handling
│   ├── mosaic_callback.py #     Mosaic & HEALPix mask overlay
│   └── phz_callbacks.py   #     PHZ PDF visualization
├── components/            # 🧩 Reusable UI components
│   └── layout.py         #     Main layout with highlighted sections
├── data/                 # 📊 Data handlers
│   ├── loader.py        #     FITS/HDF5 data loading
│   ├── catred_handler.py#     CATRED catalog processing
│   └── mermosaic.py     #     Mosaic & mask visualization
├── visualization/        # 📈 Plotting components
│   ├── traces.py        #     Trace creation (clusters, ovals, overlays)
│   └── figures.py       #     Figure layout management
└── utils/                # 🔧 Core utilities
    ├── myutils.py        #     Data processing utilities
    └── colordefinitions.py#     Color scheme management
```

### **Key Technologies & Dependencies**
- **Core Framework**: Dash 2.17+ with Plotly for high-performance visualization
- **Astronomical Libraries**: `astropy`, `healpy` for FITS/HEALPix data processing
- **Performance**: `pandas`, `numpy` for efficient data manipulation
- **Spatial Analysis**: `shapely` for polygon operations and coordinate transformations
- **UI Framework**: Bootstrap 5 for responsive design with custom styling

## 🎯 Advanced Capabilities & Data Analysis

### **Multi-Algorithm Cluster Detection**
- **PZWAV Algorithm**: 7,437 merged clusters across 11 individual tiles
- **AMICO Algorithm**: 25,843 merged clusters with enhanced detection sensitivity
- **Real-time Comparison**: Instant algorithm switching with preserved view settings
- **Statistical Analysis**: Automatic cluster count summaries and detection rate comparisons

### **CATRED High-Resolution Catalog Integration**
```python
# Advanced HEALPix Processing (NSIDE=16384)
- Sparse format support for efficient memory usage
- Masked vs unmasked data comparison modes
- Coverage threshold filtering (configurable, default: 5%)
- Interactive PHZ PDF visualization on cluster click
```

### **Interactive Data Exploration**
- **Smart Filtering**: SNR and redshift filters applied incrementally without a full re-render
- **Dynamic Layering**: Optimized trace rendering (polygons → mosaics → mask overlays → CATRED → clusters)
- **Spatial Navigation**: Advanced zoom/pan with coordinate system preservation
- **Hover Analytics**: Detailed cluster properties, tile information, and metadata
- **Cluster Matching**: Visual indication of PZWAV-AMICO cross-matched clusters with connecting ovals
- **Coverage Visualization**: HEALPix footprint overlays showing effective survey coverage

### **Remote Collaboration Features**
- **SSH Tunnel Auto-Setup**: Intelligent connection monitoring with real-time guidance
- **Connection Validation**: Automatic detection of proper SSH tunnel configuration
- **Multi-user Support**: Concurrent access capability with connection tracking
- **Cross-platform Access**: Works on any system with SSH and web browser

### **Professional Visualization Controls**
- **Aspect Ratio Management**: Equal vs free aspect ratio with proper coordinate scaling
- **Polygon Fill Toggle**: Dynamic CORE region visibility control
- **Mosaic Image Overlays**: Background astronomical images with opacity control
- **HEALPix Mask Overlays**: Effective coverage footprint with independent opacity settings
- **MER Tile Visualization**: 1,935 tile polygons with unique color coding
- **Cluster Matching Toggle**: Enable/disable matched cluster pair visualization ("PZWAV and AMICO" only; applies on Apply filters)

## 🚀 Performance & Scalability

### **Optimization Features**
- **Incremental Processing**: Filter changes re-send only the cluster traces
- **Lazy Loading Architecture**: On-demand data loading for CATRED, MOSAIC, and HEALPix mask components
- **Memory Efficiency**: Smart caching system for algorithm switching
- **Trace Management**: Optimized layer ordering and intelligent trace preservation across updates
- **Independent Overlays**: Separate control of mosaic images and HEALPix mask layers

### **Large Dataset Handling**
- **Sparse HEALPix Support**: Efficient processing of NSIDE=16384 astronomical data
- **Progressive Loading**: Staged data presentation for improved user experience
- **Background Processing**: Non-blocking data operations with progress indicators
- **Scalable Architecture**: Modular design supports future data expansion

## 🔧 Troubleshooting & Support

### **Connection Issues**

#### `bind [127.0.0.1]:8050: Address already in use`
Port 8050 of your own computer is taken, usually by an earlier SSH session. Close that session, or use another local port, e.g. `-L 8051:/tmp/clusterviz-<username>/app.sock`, and open http://localhost:8051.

#### `channel 3: open failed: connect failed`, or the page does not load
The tunnel is open but the app is not answering:
- It may still be starting: wait for its "Open in the browser" message, then reload the page.
- The username in the `-L` path must be your cluster login name.
- The app must run in the same SSH session as the tunnel. Login nodes differ between sessions.

#### The app says `/tmp/clusterviz-<username>` is not owned by you, or the socket is used by another program
The app refuses to start instead of taking it over. Remove the folder, or stop the program named in the message. If the folder belongs to another user, ask the administrators to remove it.

### **Environment & Dependencies**
```bash
# Dependency Installation Issues
pip install -r requirements.txt

# CATRED/HEALPix Support
pip install healpy astropy

# Virtual Environment Problems
./setup_venv.sh --recreate  # or: make rebuild — deletes .venv and rebuilds it
```

### **Data Access & Configuration**
```bash
# Verify Data Paths (check config.py)
ls /sps/euclid/OU-LE3/CL/ial_workspace/workdir/MergeDetCat/RR2_south/
ls /sps/euclid/OU-LE3/CL/ial_workspace/workdir/RR2_downloads/

# Custom Module Path Issues
export PYTHONPATH="${PYTHONPATH}:/path/to/cluster_visualization"
```

### **Browser & Updates**
- **`IndexError` at `inputs_state[ind]` after an update**: the tab was opened before the server restarted with new code. Hard-reload the page (Ctrl+Shift+R).
- **`Name or service not known` on bind**: conda sets `HOST=x86_64-conda-linux-gnu`; the app now pins `HOST`/`PORT` itself.
- **Slow cold start on the cluster**: the launcher prefetches the files listed in `.venv/.clusterviz-prefetch` in the background (refresh the list with `./setup_venv.sh --manifest`; disable with `CLUSTERVIZ_NO_PREFETCH=1`; reader count `CLUSTERVIZ_PREFETCH_JOBS`, default 16).
- **No `.parquet` files in `~/.cache/clusterviz`**: pyarrow is missing; the app falls back to pickle caching.

### **Performance Optimization**
- **Slow Loading**: Start with Basic View, enable Detailed View only when needed
- **Memory Issues**: Narrow filters and zoom in before enabling unmerged clusters or matched ovals
- **Large Datasets**: Enable CATRED sparse mode for NSIDE=16384 data
- **Network Latency**: Use local SSH tunnel, avoid direct server access
## 💼 Enterprise Benefits & Comparison

### **New Visualization Capabilities**

#### **🔗 Cluster Matching Visualization ("PZWAV and AMICO")**
When the algorithm is set to "PZWAV and AMICO", the application can display matched PZWAV-AMICO cluster pairs:
- **Visual Matching**: Semi-transparent green ovals connect each PZWAV cluster (square marker) with its matched AMICO cluster (diamond marker)
- **Smart Activation**: The matching clusters toggle is automatically enabled only when the algorithm is set to "PZWAV and AMICO"
- **Cross-Identification**: Uses `CROSS_ID_CLUSTER` field to link detections between algorithms
- **Interactive Overlay**: Ovals are rendered with proper layering and are toggled with the matched-clusters switch and drawn on **Apply filters**, without losing mosaic or mask data

#### **🗺️ HEALPix Mask Overlay**
Visualize the effective survey coverage using HEALPix footprint data:
- **Coverage Visualization**: Display HEALPix pixels (NSIDE=16384) showing effective coverage weight
- **Independent Control**: Separate button and opacity slider for mask overlays (independent of mosaic images)
- **Color-Coded Weights**: Viridis colormap showing coverage quality (0.8-1.0 weight range)
- **Zoom-Dependent Loading**: Automatically loads mask data for visible tiles when zoomed in
- **Performance Optimized**: Limits to 5 tiles per zoom with 30-second timeout for responsiveness
- **Trace Preservation**: Mask overlays are retained when switching algorithms or updating CATRED data

#### **🖼️ Multi-Layer Overlay System**
The application now supports independent control of multiple overlay layers:
1. **Base Layer**: Tile polygons (CORE/LEV1 regions)
2. **Mosaic Layer**: Background astronomical images with opacity control
3. **Mask Layer**: HEALPix effective coverage footprint with separate opacity
4. **CATRED Layer**: High-resolution catalog data points
5. **Cluster Layer**: Detection markers with matching ovals ("PZWAV and AMICO")

**Layer Management**:
- Each layer can be independently toggled on/off
- Opacity controls for mosaic and mask layers
- Intelligent trace preservation across data updates
- Optimized rendering order for proper visual stacking

### **Advantages over Traditional Jupyter Notebooks**
1. **🔒 Production Reliability**: No widget display issues in VS Code or remote environments
2. **⚡ Enhanced Performance**: Optimized for web browsers with client-side processing
3. **🌐 Enterprise Sharing**: Easy collaboration via URL sharing with SSH tunnel support
4. **📱 Responsive Design**: Adaptive interface works across devices and screen sizes
5. **📦 Self-contained Deployment**: Standalone HTML exports work without server dependencies
6. **🎯 Superior Interactivity**: Real-time zoom, pan, and filtering operations
7. **🔄 Algorithm Comparison**: Seamless switching between PZWAV, AMICO, and both combined with preserved settings
8. **🔗 Visual Cross-Matching**: Geometric overlay showing matched cluster pairs across algorithms
9. **🗺️ Multi-Layer Visualization**: Independent control of mosaics, masks, CATRED, cutouts, and clusters
10. **🔬 Cluster Analysis Tools**: Dedicated interface for cutout generation, CATRED boxes, and mask overlays
11. **🎛️ Trace Management**: Granular hide/show and clear controls for all overlay types
12. **🚀 Production Ready**: Scalable web service deployment with monitoring capabilities
13. **🔐 Secure Remote Access**: Built-in SSH tunnel monitoring and connection validation
14. **📊 Advanced Analytics**: CATRED masked data integration with interactive PHZ visualization
15. **🔍 Intelligent Monitoring**: Automatic detection and resolution of connectivity issues
16. **📋 Professional UI**: Bootstrap-styled tabbed interface with organized sections
17. **💾 State Preservation**: Smart trace management retains overlays across all data operations
18. **🎨 Smart UI Sections**: Single-expansion sections for cleaner, more intuitive workflows

### **Professional Development Features**
- **Modular Architecture**: Clean separation of concerns with maintainable codebase
- **Configuration Management**: Centralized settings with environment-specific configurations
- **Error Handling**: Comprehensive fallback mechanisms and user guidance
- **Performance Monitoring**: Built-in connection tracking and performance optimization
- **Extensible Design**: Plugin-ready architecture for future enhancements

## 🔄 Recent Development Milestones

### **Q4 2024: Core Infrastructure**
- ✅ **Modular Architecture Implementation**: Complete separation of data, UI, and callback layers
- ✅ **Configuration System**: Centralized path management and settings organization
- ✅ **Performance Optimization**: Client-side filtering and optimized trace layering
- ✅ **SSH Tunnel Monitoring**: Automatic connection detection with real-time user guidance

### **Q1 2025: Advanced Features**
- ✅ **CATRED Data Enhancement**: Masked HEALPix support with sparse format (NSIDE=16384)
- ✅ **Interactive PHZ Visualization**: Click-to-view photometric redshift probability plots
- ✅ **Dynamic UI Controls**: CATRED section auto-hide/show based on switch state
- ✅ **UI Layout Refactoring**: Professional highlighting with modular section organization

### **November 2025: Mosaic & Matching Enhancements**
- ✅ **HEALPix Mask Overlay**: Effective coverage footprint visualization with independent controls
- ✅ **Cluster Matching Visualization**: Oval shapes connecting matched PZWAV-AMICO pairs (BOTH mode)
- ✅ **Algorithm-Based Toggle Control**: Matching clusters switch enabled only in BOTH mode
- ✅ **Trace Preservation System**: Intelligent retention of mosaic and mask overlay layers
- ✅ **Optimized Layer Management**: Refined rendering order (polygons → mosaics → masks → CATRED → clusters)

### **November 2025 (Late): Cluster Analysis & Trace Management**
- ✅ **Cluster Analysis Tab**: Dedicated interface for cluster-specific analysis with tabbed layout
- ✅ **Cutout Generation**: MER mosaic cutouts with configurable parameters and trace management
- ✅ **CATRED Box Views**: High-resolution catalog boxes around clusters with customization
- ✅ **Mask Cutouts**: HEALPix coverage cutouts centered on selected clusters
- ✅ **Trace Management System**: Hide/Show and Clear controls for all cutout types
- ✅ **PHZ Callback Improvements**: Fixed point detection using `pointNumber` instead of `customdata`
- ✅ **Smart UI Sections**: Only one options section expands at a time for cleaner interface
- ✅ **Parameter Synchronization**: Unified controls between sidebar and cluster analysis tab

### **Current State: Enterprise-Grade Platform**
- ✅ **Multi-Layer Visualization**: Independent control of mosaics, masks, CATRED, cutouts, and cluster overlays
- ✅ **Advanced Matching Analysis**: Visual cluster cross-matching with geometric overlays
- ✅ **Interactive Cluster Analysis**: Comprehensive tools for detailed cluster investigation
- ✅ **Robust State Management**: Preserved traces and settings across all data operations
- ✅ **Professional Documentation**: Comprehensive README reflecting sophisticated architecture
- ✅ **Trace Management**: Granular control over visibility and clearing of all overlay types

### **May 2026: Performance & UX Enhancements**
- ✅ **CL-tile Information Toggle**: New sidebar control to toggle tile-based coloring and MER tile polygon rendering
- ✅ **Tile Definition Caching**: In-memory caching of tile metadata JSON to eliminate repeated disk I/O (33% reduction in render time for initial zoom)
- ✅ **Matched-cluster ovals**: The switch's hint says it needs both catalogs (PZWAV and AMICO); the ovals follow the map as you pan and zoom
- ✅ **Optimized Polygon Rendering**: Conditional MER tile polygon rendering via `show_mer_tiles and show_cltile_info` logic
- ✅ **Smart Fallback Colors**: Algorithm-specific cluster colors (royalblue/tomato) when tile coloring is disabled
- ✅ **Conditional Hovertemplates**: Dynamic hover text with optional tile ID suffix based on toggle state
- ✅ **Aladin Lite v3 View Mode**: Embedded Aladin Lite v3 sky viewer with lazy CDN loading, cluster overlay, and clientside click bridge
- ✅ **ESA Sky View Mode**: ESA Sky viewer integration via header toggle button
- ✅ **View Mode Toggle**: Header-level Standard / Aladin / ESA Sky switcher with automatic enable/disable logic
- ✅ **Default Mosaic Source Changed**: `MOSAICHandler.default_mosaic_provider` switched from `esa_sky` to `local_fits` for offline-friendly operation
- ✅ **SNR and Z Filtering in Aladin Mode**: Filter controls propagate through to Aladin view via overlay data store

### **October 2026: Sidebar Redesign & Incremental Apply**
- ✅ **Sidebar Regrouped**: Catalog → Filters → Mask → Mosaic → Display → Configuration (moved last); matched clusters moved into Filters
- ✅ **Single Apply Filters Button**: One sticky "Apply filters" bar replaces the per-filter Apply buttons and the ovals "Render" button; it lists changed filters and pending controls show a "Not applied" tag
- ✅ **Range Filter Readouts**: Selected-range readout plus synced Min/Max inputs; SNR shows only the selected algorithm's filter
- ✅ **Incremental Apply**: `TraceCreator.create_cluster_traces` + `MainPlotCallbacks._setup_apply_filters_callback` rebuild only cluster traces in the main process and patch them with `dash.Patch`; overlays and polygons stay in the browser
- ✅ **Overlay Preservation on Render**: Full Re-render keeps CATRED, mosaic and mask overlay traces and cluster members
- ✅ **Incremental Re-render**: Re-render with the algorithm already on screen takes the same patch path as Apply filters (cluster traces only); first render, algorithm changes and renders after "Use this file" stay full background renders
- ✅ **Quiet, Responsive UI**: No gradients, emoji or perpetual animations; fixed-width sidebar column on desktop, stacked below 992 px
- ✅ **Figure-Size Logging Opt-In**: `CLUSTERVIZ_LOG_FIGURE_SIZE=1` with `--log-level DEBUG`

### **October 2026 (later): Scale, Globe, Caching & Overlay Fixes**
- ✅ **Faster Startup**: Dependency presence check instead of imports, background preload of the default data, launcher prefetch for cold network storage (~80 s → ~5 s on a cold node), `--clear-cache` launcher flag
- ✅ **Plotly 6.3 / Dash 2.18**: Numpy arrays travel to the browser as typed binary; `HOST`/`PORT` pinned against conda's `HOST`
- ✅ **Viewport Culling & Density Map**: Big catalogs are sent only around the view; density heatmap above `density_threshold`; reliable request tracking with a watchdog and an "Updating clusters…" indicator; new `config.ini` `[view]` section
- ✅ **~10× Lighter Marker Updates**: gzip/brotli (`dash[compress]`), ID-only customdata, float32 positions
- ✅ **Globe Sky Overview**: HEALPix density cells and CL-tile CORE outlines on an orthographic globe, with automatic globe ↔ map handoff
- ✅ **Parquet Disk Cache**: Merged catalog, tile rows and members cached as memory-mapped Parquet (pyarrow), old pickle entries migrated on first use
- ✅ **Members Catalog on Demand**: Loaded on first use with four columns, sorted for binary-search lookup, shared by all algorithms
- ✅ **Client-side Cutout Styling**: Cutout opacity, colour scale and Hide/Show update in the browser
- ✅ **Mosaic Alignment**: Whole-tile MER mosaics resampled onto an RA/Dec grid; they now line up with cutouts and CATRED (was up to ~10″ off at tile corners)
- ✅ **Mask Cutout = Viewport Mask**: The cluster's HEALPix mask cutout uses the sidebar mask mechanism and settings, works across MER tile edges and is a separate layer
- ✅ **Click Fixes**: CATRED clicks work after loading members; cluster clicks no longer jump to the p(z) tab; members marker styling kept across filters

## 📊 Technical Specifications & Data Insights

### **Dataset Statistics**
- **PZWAV Detection**: 7,437 clusters across 11 tiles with optimized SNR filtering
- **AMICO Detection**: 25,843 clusters with enhanced sensitivity and validation
- **Spatial Coverage**: 1,935 MER tile polygons with LEV1 and CORE region definitions
- **CATRED Integration**: High-resolution catalog with coverage threshold filtering

### **Performance Metrics**
- **Rendering Speed**: Apply filters patches only cluster traces instead of re-rendering the whole figure
- **Memory Efficiency**: HEALPix sparse format reduces memory usage by ~80%
- **Connection Monitoring**: SSH tunnel validation within 1-2 seconds
- **Data Loading**: Progressive loading with visual progress indicators

### **Technology Stack**
```yaml
Core Framework: Dash 2.18 with Plotly 6.3 (typed-binary arrays)
Data Processing: astropy, healpy, pandas, numpy for astronomical data; pyarrow (Parquet cache)
Spatial Analysis: shapely for coordinate transformations and polygon operations
UI Framework: Bootstrap 5 with custom responsive styling
Performance: Client-side callbacks, lazy loading, smart caching
Monitoring: Flask middleware for SSH tunnel validation and user tracking
```

## 📚 Additional Guides

Detailed guides for specific features are available in the `docs/` directory:

| Guide | Topic |
|-------|-------|
| [`ALADIN_LITE_VIEW_GUIDE.md`](ALADIN_LITE_VIEW_GUIDE.md) | Aladin Lite v3 setup, cluster overlays, and click-bridge walkthrough |
| [`COLOR_HIPS_PIPELINE.md`](COLOR_HIPS_PIPELINE.md) | Building the local Euclid MER colour HiPS: colour tiles, pieces, Slurm batches, hipsgen logs |
| [`VIEW_MODE_SWITCHING_GUIDE.md`](VIEW_MODE_SWITCHING_GUIDE.md) | Standard, Globe and Aladin view modes; globe ↔ map handoff |
| [`BROWSE_MODE_GUIDE.md`](BROWSE_MODE_GUIDE.md) | Browse mode: sortable table of the filtered clusters, stepping with j / l, zoom per view |
| [`GALAXY_Z_HISTOGRAM_GUIDE.md`](GALAXY_Z_HISTOGRAM_GUIDE.md) | PHZ Analysis → Galaxy z: PHZ_MEDIAN histogram of the galaxies in view, Z_CLUSTER line |
| [`MOSAIC_RENDERING_UPGRADE.md`](MOSAIC_RENDERING_UPGRADE.md) | Mosaic rendering pipeline, RA/Dec resampling and `local_fits` default source |
| [`VIEWPORT_OPTIMIZATION.md`](VIEWPORT_OPTIMIZATION.md) | Cluster culling, density map, CATRED clipping |
| [`DISK_CACHING_IMPLEMENTATION.md`](DISK_CACHING_IMPLEMENTATION.md) | Parquet catalog and members caches, clearing the cache |
| [`CLUSTER_ANALYSIS_GUIDE.md`](CLUSTER_ANALYSIS_GUIDE.md) | Cluster analysis tab, cutouts, CATRED boxes, and mask cutouts |
| [`CONFIGURATION_GUIDE.md`](CONFIGURATION_GUIDE.md) | INI-based configuration system and data path setup |
| [`TILE_CACHING_AND_CONTROLS.md`](TILE_CACHING_AND_CONTROLS.md) | CL-tile toggle, tile caching, and polygon rendering controls |
| [`ZOOM_BASED_OVAL_RENDERING.md`](ZOOM_BASED_OVAL_RENDERING.md) | Viewport zoom indicator and matched-cluster oval rendering |
| [`TROUBLESHOOTING.md`](TROUBLESHOOTING.md) | Common issues and solutions |
