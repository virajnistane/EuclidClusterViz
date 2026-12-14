# ESA Euclid Mission: Cluster Detection Visualization

[![Documentation](https://readthedocs.org/projects/euclidclusterviz/badge/?version=latest)](https://euclidclusterviz.readthedocs.io/en/latest/)

**📖 Main Documentation**: https://euclidclusterviz.readthedocs.io/en/latest/
**📚 Detailed Guides**: [See cluster_visualization/docs/ for feature guides and technical documentation](cluster_visualization/docs/README.md)

An advanced interactive web-based visualization platform for astronomical cluster detection data from the ESA Euclid Mission. This sophisticated Dash application provides real-time analysis capabilities with comprehensive data integration, advanced filtering controls, interactive cluster analysis tools, and seamless remote access support.

## 📑 Table of Contents

- [Quick Remote Access Setup](#-quick-remote-access-setup)
- [Overview](#-overview)
- [Environment Requirements](#-environment-requirements)
- [Key Features](#-key-features)
  - [Advanced Data Analysis](#-advanced-data-analysis)
  - [Cluster Analysis Tools](#-cluster-analysis-tools)
  - [Professional UI Controls](#️-professional-ui-controls)
  - [Enterprise Remote Access](#-enterprise-remote-access)
  - [Performance Optimization](#-performance-optimization)
- [Project Structure](#-project-structure)
- [Quick Start](#-quick-start)
- [Configuration](#configuration)
- [Command-Line Options](#️-command-line-options)
- [Feature Usage Guide](#-feature-usage-guide)
  - [Cluster Analysis Workflow](#cluster-analysis-workflow)
  - [PHZ Analysis](#phz-photometric-redshift-analysis)
  - [Cluster Matching Visualization](#cluster-matching-visualization)
  - [Globe Sky Overview](#globe-sky-overview)
  - [Large Catalogs on the Sky Map](#large-catalogs-on-the-sky-map)
  - [HEALPix Mask Overlay](#healpix-mask-overlay)
  - [Mosaic Image Background](#mosaic-image-background)
  - [Layer Management](#layer-management)
- [Architecture & Technical Specifications](#️-architecture--technical-specifications)
- [Development Environment](#️-development-environment)
- [Advanced Capabilities & Data Analysis](#-advanced-capabilities--data-analysis)
- [Performance & Scalability](#-performance--scalability)
- [Troubleshooting & Support](#-troubleshooting--support)
- [Enterprise Benefits & Comparison](#-enterprise-benefits--comparison)
- [Recent Development Milestones](#-recent-development-milestones)
- [Technical Specifications & Data Insights](#-technical-specifications--data-insights)
- [Detailed Feature Guides](#-detailed-feature-guides)

---

## 🔗 Quick Remote Access Setup

Access the application on a remote server (**location of the stored data**) using SSH port forwarding.

> **Port assignment**: The app automatically assigns each user a personal port derived from their system UID (`8050 + uid % 1000`). This ensures multiple users on the same node never collide. The exact port is printed at startup — you only need it for the manual tunnel method below.

---

### **Setup**

**Step 0: Clone the repository on the remote server** (first time only)

Log in to the cluster normally:
```bash
ssh username@remote-server.domain
# Example for CC-IN2P3:
# ssh vnistane@cca.in2p3.fr
```
Then clone and set up:
```bash
git clone https://github.com/virajnistane/EuclidClusterViz.git
```

**Step 1: Start the app on the remote server**
```bash
cd /path/to/EuclidClusterViz
./launch.sh
```
At startup the app prints your personal port and the exact tunnel command, e.g.:
```
┌─────────────────────────────────────────────────────────────┐
│  🖥️  REMOTE ACCESS — run this on your LOCAL machine:        │
│                                                             │
│ 1) ssh -L 8050:localhost:<YOUR_PORT> <user-name>@<HOSTNAME> │
│ 2) cd /path/to/ClusterViz                                   │
│ 3) ./launch.sh                                              │
│ 4) Then open in browser:  http://localhost:8050             │
└─────────────────────────────────────────────────────────────┘
```

**Step 2: Open an SSH tunnel from your local machine**
```bash
# Use the exact command printed at startup — note: local port is always 8050,
# remote port is your personal UID-based port (printed at app startup)
ssh -L 8050:localhost:<YOUR_PORT> username@remote-server.domain
cd /path/to/EuclidClusterViz
./launch.sh
```

> **🔧 Troubleshooting — `bind [127.0.0.1]:8050: Address already in use`**
> A previous tunnel is still holding port 8050 on your local machine. Kill it first:
> ```bash
> lsof -ti :8050 | xargs kill -9 2>/dev/null; true
> ```
> Then retry the `ssh -L` command.

**Step 3: Access in your browser**
```
http://localhost:8050
```

Keep the SSH connection alive while using the application.

---

**Step 4 (optional): Add an SSH config entry** — then `ssh ecv-ccin2p3` does everything in one command

Add the following to `~/.ssh/config` on your **local machine**, replacing the placeholders:

```
Host ecv-ccin2p3                     # or any other alias
  HostName cca.in2p3.fr              # or your cluster hostname
  User <YOUR-USERNAME>               # e.g. vnistane
  IdentityFile ~/.ssh/id_rsa         # path to your SSH key (omit if using password)
  ForwardX11 yes
  RequestTTY yes
  RemoteCommand cd ~/ClusterViz && exec $SHELL --login
  GSSAPIAuthentication yes           # remove if your cluster doesn't use Kerberos
  GSSAPIDelegateCredentials yes      # remove if your cluster doesn't use Kerberos
  LocalForward 8050 127.0.0.1:<YOUR_PORT>  # YOUR_PORT = 8050 + (your UID % 1000)
```

> **Finding your UID-based port**: log in once normally and run:
> ```bash
> python3 -c "import os; print(8050 + os.getuid() % 1000)"
> ```
> Use that number for `LocalForward`. It never changes.
>
> **🔧 Troubleshooting — `bind: Address already in use`**: kill the stale local tunnel first:
> ```bash
> lsof -ti :8050 | xargs kill -9 2>/dev/null; true
> ```

Once configured:
```bash
ssh ecv-ccin2p3   # connects, opens tunnel, lands in ~/ClusterViz
./launch.sh       # start the app
# then open http://localhost:8050 in your browser
```

---

### **Already logged in without `-L`?**

If you are already connected to the remote node in an existing SSH session (without port forwarding), open a **new terminal** on your local machine and run the tunnel command printed by the app — no need to disconnect.

---

### **Connection Verification**
When successfully connected, you'll see:
```
✓ User successfully connected at 16:21:57
  ✓ SSH tunnel appears to be working correctly
  Browser: Mozilla/5.0 (...)
  Connection from: 127.0.0.1
```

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

## 🔧 Environment Requirements

**Modern Package Management**: Uses `pyproject.toml` with optional `uv` for 10-100x faster installations

**Python requirement**: Python 3.14. If `uv` is missing, the setup script installs it in `$HOME/.local/bin` and uses it to download and manage Python 3.14.

The app runs from a `uv`-managed virtual environment (`.venv`) that holds all dependencies:

```bash
# Recommended: One-command setup with automatic uv integration
./setup_venv.sh

# The script will:
# 1. Create virtual environment (.venv)
# 2. Install uv in user scope if needed, then create the Python environment
# 3. Install cluster-visualization package from pyproject.toml
# 4. Install all dependencies (10-100x faster with uv)
```

**Keeping the environment up to date**: every launch (`./launch.sh`, `make run`) runs `./setup_venv.sh --if-stale` first. It does nothing when `.venv` still matches `uv.lock` and `pyproject.toml` (a hash is stored in `.venv/.clusterviz-sync`), and re-syncs once after a pull that changed them. Extras installed earlier (dev, docs) are kept. Set `CLUSTERVIZ_NO_AUTOSYNC=1` to skip the check (e.g. on an offline node).

| Command | Effect |
|---------|--------|
| `./setup_venv.sh` | Create or update `.venv` (installs uv if needed) |
| `./setup_venv.sh --dev` / `--docs` / `--test` | Also install that extra (pytest/black/mypy, Sphinx, coverage) |
| `./setup_venv.sh --notebooks` | Also install matplotlib, ipykernel, and nbformat for `notebooks/*.ipynb` |
| `./setup_venv.sh --all-extras` | Install all extras (dev, docs, test) |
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

The setup script registers Bash completion for `launch.sh` in `~/.bashrc`. Open a new Bash shell (or source the completion file directly) to complete launcher flags; after `--config`, file and directory names are completed.

**Package Configuration**: Modern `pyproject.toml` setup with:
- **Build system**: Hatchling (fast, modern) with setuptools fallback
- **CLI commands**: `cluster-viz` and `cluster-viz-test` after installation
- **Development tools**: pytest, black, mypy, pylint (optional)
- **Optional uv**: Automatic bootstrapping for faster installations

**Core Dependencies**: `plotly`, `pandas`, `numpy`, `astropy`, `healpy`, `shapely`, `dash`, `dash-bootstrap-components`, `psutil`, `diskcache`

## 🎯 Key Features

### 🔬 **Advanced Data Analysis**
- **Algorithm Comparison**: Real-time switching between PZWAV, AMICO, and combined ("PZWAV and AMICO") catalogs
- **Cluster Matching**: Visual overlay showing matched PZWAV-AMICO cluster pairs with connecting ovals ("PZWAV and AMICO" only)
- **Interactive Cluster Analysis**: Dedicated tab with cutout generation, CATRED box views, and mask cutouts
- **Smart Filtering**: SNR, redshift and richness filters applied incrementally (cluster traces only) with preserved zoom states
- **Uploaded ID Filtering**: Restrict merged-catalog analysis using uploaded cluster-ID lists from `.txt`, `.dat`, or `.csv` files
- **CATRED Integration**: High-resolution masked data with effective coverage thresholding
- **Mosaic Visualization**: Dynamic MER tile mosaic loading with opacity controls and ESA/local provider selection
- **ESA Sky HiPS Integration**: Fetch cutouts from public CDS hips2fits service in FITS (32-bit) or JPEG format
- **HEALPix Mask Overlay**: Effective coverage footprint visualization with configurable opacity
- **Globe Sky Overview**: Whole-sky view with filtered cluster density as HEALPix cells and CL-tile outlines; zooming in hands over to the 2-D map at the same place and back
- **Large Catalogs**: The sky map sends only the clusters around the current view and switches to a density map when the visible area holds too many
- **Browse Mode**: A header switch opens a sortable, paged table of every cluster that passes the applied filters (whole sky). Picking a row, ◀ / ▶ or `j` / `l` selects the cluster as a left click would and zooms to it in the current view ([guide](cluster_visualization/docs/BROWSE_MODE_GUIDE.md))
- **External Catalogs**: Add any galaxy catalog (NED spec-z, Euclid spec-z, other surveys) or cluster catalog (SPT, Planck, ACT, eROSITA, redMaPPer…) from a path on the cluster by mapping its columns; galaxies get CATRED matches by OBJECT_ID or position and their spec-z on the p(z) plot; clusters are cross-matched with the Euclid clusters (radius and Δz/(1+z)), linked on the map and listed in the cluster card; a "with / without a match" cluster filter covers both ([guide](cluster_visualization/docs/GALAXY_CATALOGS_GUIDE.md))
- **PHZ Analysis**: Interactive photometric redshift probability distribution plots with improved click detection, a Galaxy z sub-tab (PHZ_MEDIAN histogram of the CATRED galaxies and members in view, with the selected cluster's Z_CLUSTER; [guide](cluster_visualization/docs/GALAXY_Z_HISTOGRAM_GUIDE.md)) and a cluster-data sub-tab that follows algorithm, viewport, SNR, redshift, and uploaded ID filters

### 🎨 **Cluster Analysis Tools**
- **Cutout Generation**: Create MER mosaic cutouts centered on selected clusters; opacity and colour scale restyle the cutout live in the browser
- **CATRED Box Views**: Load high-resolution catalog data in a box around clusters with customizable parameters
- **Mask Cutouts**: The sidebar's HEALPix mask over a size × size arcmin box around the cluster, using the sidebar's mask type and "Show inverted" setting; works near MER tile edges and is a separate layer with its own Hide/Clear
- **Trace Management**: Independent hide/show and clear controls for cutouts, CATRED boxes, and mask overlays
- **Parameter Synchronization**: Unified controls between sidebar and cluster analysis tab
- **Single-Section Expansion**: Only one options section visible at a time for cleaner interface

### 🖥️ **Professional UI Controls**
- **Tabbed Interface**: Separate tabs for main visualization and cluster analysis
- **Configuration Section**: Last collapsible sidebar section, showing the active merged catalog file and tile data paths, read live from the loaded configuration with abbreviated display and full path on hover
- **Highlighted Section Headers**: Clear visual hierarchy with Bootstrap styling
- **Dynamic Visibility**: Context-aware control hiding/showing based on user selections
- **Algorithm-Based Toggle Control**: Matched-clusters switch enabled only when the algorithm is "PZWAV and AMICO"
- **Render Button State**: The main button reads "Render clusters" before the first render and "Re-render · <algorithm>" afterwards
- **Single Apply for Filters**: One sticky "Apply filters" button applies every filter; it lists what changed ("Changed: Redshift, SNR") and pending controls show a "Not applied" tag
- **Responsive Design**: Sidebar is a fixed ~300–380 px column beside the plot on desktop and stacks above it below 992 px
- **Quiet Visual Style**: Neutral surfaces, one accent colour, flat sections, tabular numerals, visible focus rings and reduced-motion support
- **Onboarding**: Getting Started modal on first visit; Tutorial menu with a quick tour, a full walkthrough, and a detailed tour of each sidebar section (also started from the ? next to each section header)
- **Intuitive Workflow**: Guided user experience with helpful tooltips and status indicators
- **Stable CATRED Render Gating**: CATRED render button state now follows the actual plot zoom window robustly across zoom, pan, dragmode changes, and rerenders
- **Mosaic & Mask Management**: Separate controls for background images and HEALPix footprint overlays
- **ESA Format Selector**: Dropdown to choose FITS (high quality) or JPEG (faster) for ESA Sky cutouts — visible only when ESA provider is active
- **Collapsible Sections**: Organized controls with expandable/collapsible cards

### 🌐 **Enterprise Remote Access**
- **Per-user port assignment**: Each user gets a deterministic port (`8050 + uid % 1000`) — no collisions between users on the same node
- **Fixed local URL**: tunnel always maps to `localhost:8050` regardless of the remote port — bookmark once
- **SSH Tunnel Monitoring**: Automatic detection and setup guidance; prints exact tunnel command at startup
- **Connection Validation**: Real-time feedback on tunnel status and user connectivity

### ⚡ **Performance Optimization**
- **Incremental Filtering**: Apply filters rebuilds only the cluster traces in the main server process and patches them into the figure
- **Viewport Culling & Density Map**: Big catalogs are sent only around the view (with a margin so pans need no request); a density heatmap replaces markers when too many are visible
- **Light Marker Payload**: gzip/brotli responses, ID-only customdata and float32 positions (~10× less data per zoom/pan update)
- **Parquet Disk Cache**: Merged catalog, tile rows and members are cached as memory-mapped Parquet (pyarrow); pickle fallback without pyarrow
- **Members Catalog on Demand**: Loaded on the first Members click with only the needed columns, sorted for binary-search lookup and shared by all algorithms
- **Fast Cold Start**: While the app starts, the launcher reads the exact files it imports (a manifest written by `setup_venv.sh`) into the page cache in the background; default data preloads in the background once the port is open
- **Background Callbacks**: Heavy data-loading operations run as true background tasks with real percentage progress bars (powered by `diskcache` and Dash `background=True`)
- **Layered Rendering**: Optimized trace ordering (polygons → mosaics → mask overlays → CATRED → clusters)
- **Preserved State**: Zoom levels and filter settings maintained during updates
- **Efficient Caching**: Smart data caching with trace preservation for smooth interactions
- **Trace Preservation**: Mosaic and mask overlay traces retained across data updates
- **Color-coded tiles** for easy identification
- **Aspect ratio controls** for optimal viewing
- **Plot size adjustment** for different screen sizes
- **Responsive web interface** that works reliably across different browsers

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
│       ├── figures.py              # 🎨 Figure layout management
│       └── catred_proximity.py     # 🎯 CATRED proximity detection & glow traces
├── callbacks/
│   ├── main_plot.py                # 🎯 Core plotting callbacks
│   ├── catred_callbacks.py         # 🔬 CATRED-specific callbacks
│   ├── mosaic_callback.py          # 🖼️ Mosaic & mask overlay callbacks
│   ├── ui_callbacks.py             # 🎛️ UI control callbacks
│   ├── phz_callbacks.py            # 📊 PHZ analysis callbacks
│   └── cluster_modal_callbacks.py  # 🔍 Cluster analysis tab callbacks
├── ui/
│   └── layout.py                   # 🖥️ Dash layout components
├── core/
│   └── app.py                      # 🏗️ Core application management
└── utils/
    ├── myutils.py                  # 🛠️ Utility functions
    ├── colordefinitions.py         # 🎨 Color schemes
    ├── spatial_index.py            # 🌐 KD-tree spatial index for proximity queries
    ├── disk_cache.py               # 💾 Disk-based trace caching
    └── memory_manager.py           # 📊 Memory monitoring utilities
```

### **Launch Scripts & Configuration**
```
📁 Root Directory/
├── launch.sh                       # 🚀 Universal launcher (recommended)
├── setup_venv.sh                   # 🔧 Virtual environment setup with uv
├── pyproject.toml                  # 📦 Modern Python package config
├── config.ini                      # ⚙️ Default configuration
├── config_local.ini                # 🔒 Personal config (gitignored)
├── requirements.txt                # 📋 Legacy dependencies (backup)
└── README.md                       # 📖 This documentation

📁 cluster_visualization/scripts/
├── launch.sh                       # 🚀 Remote launcher wrapper
├── run_dash_app_venv.sh            # 🔧 Venv-aware app runner
└── run_remote_dash.sh              # 🌐 Interactive remote setup helper
```

### **Package Management (pyproject.toml)**

Modern Python packaging with `pyproject.toml`:

```toml
# Build system: Hatchling (fast) with setuptools fallback
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

# CLI commands available after installation
[project.scripts]
cluster-viz = "cluster_visualization.src.cluster_dash_app:main"
cluster-viz-test = "cluster_visualization.tests.run_all_tests:main"

# Dependencies managed in pyproject.toml (Python 3.14+)
[project]
requires-python = ">=3.14"
dependencies = ["plotly==5.17.0", "pandas>=2.3.3,<3.0", "numpy>=2.3.0,<3.0", ...]

# Optional development dependencies
[project.optional-dependencies]
dev = ["pytest>=8.4.2", "black>=25.9.0", "mypy>=1.18.1", ...]
```

**Installation Commands**:
```bash
# Standard installation (uses uv if available)
pip install -e .

# With uv (10-100x faster, auto-installed by setup_venv.sh)
uv pip install -e .

# Install with development dependencies
pip install -e ".[dev]"
uv pip install -e ".[dev]"

# Install specific dependency groups
pip install -e ".[test]"   # Testing tools
pip install -e ".[docs]"   # Documentation tools
pip install -e ".[all]"    # Everything
```

**CLI Commands** (available after installation):
```bash
cluster-viz              # Launch the Dash application
cluster-viz-test         # Run all tests
```

## 🚀 Quick Start

### 1. **One-Time Setup** (Fast with uv!)
```bash
# Clone the repository
git clone https://github.com/virajnistane/EuclidClusterViz.git
cd EuclidClusterViz

# Run setup (installs uv automatically for 10-100x faster installation)
./setup_venv.sh

# Setup process:
# ✓ Creates .venv (Python 3.14 managed by uv)
# ✓ Installs uv package manager (automatic)
# ✓ Installs cluster-visualization package
# ✓ Installs all dependencies (blazing fast with uv)
# ✓ Optional: ./setup_venv.sh --dev for pytest, black, mypy (no prompt)
# Later launches re-sync .venv automatically when uv.lock changes
```

### 2. **Launch Application** (Multiple Options)
```bash
# 🎯 Option 1: Use CLI command (after setup)
cluster-viz

# 🚀 Option 2: Universal launcher (auto-activates venv)
./launch.sh

# 🔧 Option 3: With custom configuration
./launch.sh --config /path/to/custom_config.ini
cluster-viz --config /path/to/custom_config.ini

# 🌐 Option 4: Enable external access
cluster-viz --external

# 📝 Option 5: Direct Python execution
python cluster_visualization/src/cluster_dash_app.py

# View all available options
python cluster_visualization/src/cluster_dash_app.py --help
```

**💡 Tip**: Use `--config` to quickly switch between different datasets or testing/production environments without modifying your default configuration.

### 3. **Application Interface**
The app opens with a tabbed interface:

#### **Main Visualization Tab**
The header toggle switches between **Standard View** (the 2-D sky map), **Globe** (whole-sky density overview) and **Aladin View** (enabled once the map is zoomed in to `aladin_enter_fov`, 0.25° by default; right-click a cluster > **Zoom to cluster** gets there). The **Browse** switch beside them opens a table of the filtered clusters below the map, to step through them one by one ([guide](cluster_visualization/docs/BROWSE_MODE_GUIDE.md)).

The sidebar starts with the **Render clusters** button (later **Re-render · <algorithm>**), followed by collapsible sections:
- **Catalog**: Detection algorithm (PZWAV, AMICO, or PZWAV and AMICO), CL-tile information, unmerged clusters
- **Filters**: Redshift, SNR (only the selected algorithm's filter is shown), Richness (Off / ZP / RS with quality flags), Cluster-ID list upload (`.txt`, `.dat`, or `.csv`; for `.dat` files column 0 is used as the ID source; **Clear** removes the list), External catalogs (only clusters with, or without, a match in the chosen galaxy or cluster catalogs), and Show matched clusters (CAT-CL)
  - Each range filter shows the selected range against the data range ("5.00 – 45.10 of 2.31 – 45.10") with Min/Max number inputs synced to the slider
  - Filters take effect only when you press the sticky **Apply filters** button at the bottom of the section; it lists what changed and each pending control shows a **Not applied** tag
- **Mask**: High-res CATRED data and the HEALPix effective-coverage mask overlay
- **External catalogs**: Your own galaxy and cluster catalogs on the map, added from a file path with a column-mapping dialog; CATRED sources near the galaxies and Euclid counterparts of the clusters ([guide](cluster_visualization/docs/GALAXY_CATALOGS_GUIDE.md))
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

#### **PHZ Analysis**
- 📈 **PHZ_PDF Viewer**: Click CATRED points to inspect photometric redshift probability distributions
- 🌌 **Galaxy z Sub-tab**: Histogram of PHZ_MEDIAN for the galaxies on the map in the current view (CATRED MER-tile render, CATRED box, cluster members; one overlaid histogram each, shared bins, counts). Follows pans, zooms, legend toggles and the CATRED coverage threshold; the selected cluster's Z_CLUSTER is a dashed line (none when no cluster is selected). Bins slider and log-y switch ([guide](cluster_visualization/docs/GALAXY_Z_HISTOGRAM_GUIDE.md))
- 📊 **Cluster Data Sub-tab**: Histogram and SNR-vs-redshift views are generated from the merged catalog after applying the current algorithm, viewport, SNR, redshift, and uploaded cluster-ID filters
- 🔁 **Manual Refresh**: Use the cluster-data Refresh button, switch to the sub-tab, or change the bins slider to recompute the PHZ cluster-data plots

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

# Using remote access script
./cluster_visualization/scripts/run_remote_dash.sh --config custom.ini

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
- **`[view]`** - Sky map and globe: `cull_min_clusters`, `max_points_sent`, `density_threshold`, `nside_max`, `globe_max_cells`, `map_enter_fov`, `globe_enter_fov`, `aladin_enter_fov` (see the [Configuration Guide](cluster_visualization/docs/CONFIGURATION_GUIDE.md))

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

`matplotlib`, `ipykernel`, and `nbformat` are notebook-only dependencies; install them with `./setup_venv.sh --notebooks`. `nbformat` is required for Plotly's rich notebook renderer. Keep matplotlib out of the app's environment otherwise: when it is installed, `import healpy` also loads `matplotlib.pyplot`, which roughly doubles healpy's import time and is very slow on a cold node.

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
    --external       Allow external access (binds to 0.0.0.0 instead of 127.0.0.1)
    --remote         Alias for --external (for backward compatibility)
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

# External access (for network deployment)
python cluster_visualization/src/cluster_dash_app.py --external

# Combined: custom config with external access
python cluster_visualization/src/cluster_dash_app.py --config production.ini --external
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

- **`--external`** (Python only):
  - Accessing from other machines on the network
  - Accessing from other machines on the network
  - Running on a server accessible to multiple users
  - Container/cloud deployments
  - **Note**: Use SSH tunneling for secure remote access (recommended). With `--external`, anyone who reaches
    the port can use the app, including the External catalogs file-path field, which reads any file your account can read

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
- Tune all three in `config.ini` `[view]` (see the [Viewport Optimization guide](cluster_visualization/docs/VIEWPORT_OPTIMIZATION.md))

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
2. **Select Provider**: **Local MER colour (PNG)** (default when `[paths] color_tiles` is set; its source list starts with the preset of the Aladin colour HiPS), **Local MER Fits (VIS)** (on-disk tiles) or **ESA Sky (Public HiPS)** (online cutout)
3. **Select Source** (ESA Sky only): Pick from available HiPS surveys (e.g., DSS2 Color, Euclid VIS)
4. **Select Image Format** (ESA Sky only): Choose between:
   - **FITS (32-bit, high quality)** — 32-bit float, WCS-derived bounds, percentile normalisation
   - **JPEG (8-bit, faster)** — 8-bit, geometric bounds, max-pixel normalisation
5. **Zoom In**: Zoom to a region smaller than 2° × 2°
6. **Click "Load mosaic for this view"**: Loads background images for visible tiles
7. **Adjust Opacity**: Use the mosaic opacity slider (0.0-1.0)
8. **Multiple Layers**: Mosaics and masks can be displayed simultaneously

**Image Quality Notes**:
- FITS format preserves full dynamic range and uses robust 1st–99.5th percentile stretch
- ESA cutouts and local MER cutouts are LANCZOS-resized to a target matching the actual cutout pixel dimensions (capped at 512 px), preventing unnecessary upsampling overhead
- Full-tile MER mosaics (sidebar render) use a configurable scale factor for display; cluster-centred cutouts adapt their output size automatically so the LANCZOS step remains fast regardless of zoom level
- The ESA image resolution is ultimately limited by the HiPS pyramid order of the selected survey
- Local MER tiles are resampled onto a regular RA/Dec grid before display, so the whole-tile image lines up with cluster cutouts and CATRED (a TAN tile is not a rectangle in RA/Dec; stretching it misplaced sources by up to ~10″ at the corners). Areas of the RA/Dec box outside the tile are transparent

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

```python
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

### **Modern Package Management**
```bash
# 🚀 Fast Setup with uv (10-100x faster than pip)
./setup_venv.sh  # Installs uv in user scope if missing

# Package installed in editable mode
pip install -e .          # Standard (slower)
uv pip install -e .       # With uv (faster)

# Install development dependencies
pip install -e ".[dev]"   # pytest, black, mypy, pylint
uv pip install -e ".[dev]" # Same, but faster

# Run tests
cluster-viz-test          # CLI command
pytest cluster_visualization/tests/

# Code formatting
black cluster_visualization/

# Type checking  
mypy cluster_visualization/
```

### **Supported Deployments**

The application requires Python 3.14 or newer and runs from the `uv`-managed `.venv`. EDEN-3.1 activation is not required.

```bash
# Create and activate the environment (uv manages Python and dependencies)
./setup_venv.sh && source .venv/bin/activate

# Quick Launch
cluster-viz                # CLI command (after installation)
./launch.sh                # Shell launcher (auto-activates venv)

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
    ├── colordefinitions.py#     Color scheme management
    ├── spatial_index.py  #     KD-tree spatial index (CATREDSpatialIndex)
    ├── disk_cache.py     #     Disk-based trace caching
    └── memory_manager.py #     Memory monitoring utilities
```

### **Key Technologies & Dependencies**
- **Package Management**: Modern `pyproject.toml` with Hatchling build backend
- **Fast Installation**: Optional `uv` for 10-100x faster package installation
- **Core Framework**: Dash 2.14+ with Plotly 5.17 for high-performance visualization
- **Astronomical Libraries**: `astropy`, `healpy` for FITS/HEALPix data processing
- **Performance**: `pandas`, `numpy` for efficient data manipulation, `psutil` for monitoring
- **Spatial Analysis**: `shapely` for polygon operations and coordinate transformations
- **UI Framework**: Bootstrap 5 for responsive design with custom styling
- **Development Tools**: pytest, black, mypy, pylint (optional `[dev]` dependencies)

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

### **Build & Installation Performance**
- **uv Package Manager**: 10-100x faster than pip for package installation
  - Automatic installation in user scope by `setup_venv.sh`
  - Parallel downloads and installations
  - Shared package cache across environments
  - Example: Full dependency install ~10s with uv vs ~5min with pip
- **Hatchling Build Backend**: Modern, fast Python package builds
- **Editable Install**: Development mode with instant code changes

### **Runtime Optimization Features**
- **Incremental Processing**: Filter changes re-send only the cluster traces
- **Background Callbacks**: All heavy data-loading operations use Dash `background=True` with `DiskcacheManager` — real percentage progress bars keep users informed and buttons are disabled to prevent duplicate requests
- **Lazy Loading Architecture**: On-demand data loading for CATRED, MOSAIC, and HEALPix mask components
- **Memory Efficiency**: Smart caching system for algorithm switching with `psutil` monitoring
- **Trace Management**: Optimized layer ordering and intelligent trace preservation across updates
- **Independent Overlays**: Separate control of mosaic images and HEALPix mask layers
- **Startup Timing**: Performance instrumentation shows bottlenecks (venv activation, imports)

### **Large Dataset Handling**
- **Sparse HEALPix Support**: Efficient processing of NSIDE=16384 astronomical data
- **Progressive Loading**: Staged data presentation for improved user experience
- **Background Processing**: Non-blocking data operations with progress indicators
- **Scalable Architecture**: Modular design supports future data expansion
- **Viewport-based Rendering**: Only render visible data (zoom-based oval filtering)

### **Performance Benchmarks**
- **Package Installation**: 10s (uv) vs 5min (pip) for full setup
- **Virtual Environment**: ~0.15s activation time
- **Dependency Checks**: ~1.1s for all imports (healpy, plotly, pandas, etc.)
- **Startup Time**: ~1.3s total (venv + deps)

## 🔧 Troubleshooting & Support

### **Port Conflicts**

#### `bind [127.0.0.1]:8050: Address already in use` (local machine)
A previous SSH tunnel is still holding port 8050 locally. Kill it and retry:
```bash
lsof -ti :8050 | xargs kill -9 2>/dev/null; true
ssh -L 8050:localhost:<YOUR_PORT> username@remote-server.domain
```

#### `8184 address already in use` / app falls back to port `9184` (remote)
A stale ClusterViz process from a previous session is still running on your UID port. The app automatically kills its own stale process before binding, so restarting the app should self-heal. If it still falls back:
```bash
# On the remote node — find and kill your own stale process:
lsof -ti :8184 -sTCP:LISTEN | xargs kill -9 2>/dev/null; true
# Then relaunch
./launch.sh
```
Replace `8184` with your actual UID port (`python3 -c "import os; print(8050 + os.getuid() % 1000)"`).

#### App started on a fallback port (e.g. `9184`) but tunnel points to `8184`
Update your tunnel to match the port printed at startup:
```bash
# Kill old tunnel locally:
lsof -ti :8050 | xargs kill -9 2>/dev/null; true
# Open new tunnel with the correct remote port:
ssh -L 8050:localhost:9184 username@remote-server.domain
```

### **Connection Issues**
If you can't access the application:
- Check the port printed at startup — it is personal to your UID, not always 8050
- Verify your SSH tunnel maps `localhost:8050 → remote:<YOUR_PORT>` (command printed at startup)
- Keep the SSH connection alive while using the app
- Already logged in without `-L`? Open a **new terminal** on your local machine and run the tunnel command — no need to disconnect

### **Environment & Dependencies**
```bash
# Full reinstallation (recommended)
./setup_venv.sh  # Installs uv in user scope if needed and sets up .venv

# Manual dependency installation
pip install -e .              # Install from pyproject.toml
uv pip install -e .           # Faster with uv

# Specific packages (if needed)
pip install healpy astropy
uv pip install healpy astropy  # Faster

# Development tools
pip install -e ".[dev]"       # pytest, black, mypy, pylint

# uv not working? Fall back to pip
pip install -e .              # Works without uv
```

### **Package Installation Issues**
```bash
# pyproject.toml build errors
pip install --upgrade pip setuptools wheel
pip install hatchling  # Install build backend

# Fallback to setuptools (if hatchling fails)
# Edit pyproject.toml: uncomment setuptools, comment hatchling

# uv installation failed?
# Script automatically falls back to pip - no action needed

# Check installed package
pip show cluster-visualization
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
- **Slow Installation**: Run `./setup_venv.sh`; it installs uv in user scope if needed and syncs the locked dependencies.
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
2. **Mosaic Layer**: Background astronomical images (local MER FITS or ESA Sky HiPS) with opacity and format controls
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

### **March 2026: ESA Sky Mosaic Quality & UI Improvements**
- ✅ **ESA Cut-out Orientation Fix**: Corrected both-axis inversion and RA alignment (cos(dec) correction) for ESA Sky cutouts
- ✅ **FITS Format Support**: Added `esa_cutout_format = fits/jpg` config key; FITS path uses 32-bit float data, WCS-derived corner bounds, and `wcs.WCS.celestial` to handle degenerate Stokes/spectral axes
- ✅ **Percentile Normalisation**: Robust 1st–99.5th percentile stretch with IQR outlier fencing, shared between local MER FITS and ESA FITS paths via `_percentile_normalize()` helper
- ✅ **LANCZOS Upsampling**: ESA cutouts LANCZOS-resized to display canvas before handing to Plotly, eliminating browser bilinear upscaling blur
- ✅ **Format Dropdown in UI**: `mosaic-esa-format-selector` dropdown (FITS / JPEG) shown only when ESA provider is active; format is passed through callback `State` and applied per render call without touching the server-side default
- ✅ **Format-Aware Cache Key**: Cache key extended to `provider|source|tile|format` so switching format always re-fetches rather than serving a stale entry

### **March 2026 (Late): Config Display & Background Progress**
- ✅ **App Configuration Sidebar Section**: Collapsible "⚙️ App Configuration" card in the sidebar showing the active merged catalog file and individual tile data paths read live from the configuration — abbreviated to the last two path segments with full path available on hover
- ✅ **Real Background Progress Bars**: Replaced naive animated stripe bars with true `background=True` Dash callbacks backed by `diskcache` (v5.6.3) via `DiskcacheManager`; progress bars report actual completion percentages during data loading rather than indeterminate spinners
- ✅ **Progress on All Heavy Callbacks**: Background progress implemented across all four heavy operations — main cluster render (`update_plot`), CATRED data render (`manual_render_catred_data`), mosaic tile render (`render_mosaic_images` with per-tile progress), and cluster analysis tab actions (`handle_tab_actions`)
- ✅ **Per-Tile Mosaic Progress**: `load_mosaic_traces_in_zoom` accepts an optional `progress_callback` hook; the mosaic callback passes a closure that maps tile index to a 30%–90% progress range as each tile is fetched and decoded
- ✅ **Button Disable During Loading**: All action buttons are automatically disabled while a background callback is running and re-enabled on completion, preventing duplicate submissions

### **April 2026: Layer Ordering, Colorbar, Bug Fixes & Code Quality**
- ✅ **Trace Layer Ordering Enforced**: All five callbacks now guarantee the rendering order `MER-tile polygons → mosaic/ESA-cutout → HEALPix mask → CATRED → cluster` when reassembling the figure in-place; MER-Tile polygon traces were previously misclassified into the cluster bucket
- ✅ **CL-Tile ID in Mosaic Hover**: `create_mosaic_image_trace()` and `create_mosaic_cutout_trace()` now show `CL-Tile: <id>` in the hovertemplate by looking up the tile mapping from cltiledef JSON files
- ✅ **Corrected → Effcov Mask Fallback**: `_get_mask_footprint_in_viewport()` transparently falls back to the per-tile effective-coverage mask when the corrected mask returns no pixels for the current viewport
- ✅ **HEALPix Mask Colorbar Fixed**: The standalone colorbar trace is now a `go.Scatter(x=[None])` with marker colorscale — the previous `go.Heatmap(visible="legendonly", showlegend=False)` approach was self-contradicting and never rendered
- ✅ **Mosaic Cutout Render Speed**: `create_mosaic_cutout_trace()` no longer blindly upsamples a ~100×100 cutout to 1920×1920 via LANCZOS; output is now capped at 512 px, cutting render time by ~60–80 % and unblocking sequential overlay rendering
- ✅ **CATRED Hide Button Bug Fixed**: Clientside JS changed from `.includes('CATRED')` to `.startsWith('CATRED')`, preventing cluster traces like `"PZWAV (Merged, near CATRED)"` from being accidentally hidden
- ✅ **CATRED Trace Name Filters Updated**: All `_extract_existing_catred_traces()` methods use `"CATRED" in trace["name"]` instead of stale hardcoded strings, fixing silent trace loss on every display-options update
- ✅ **Mask Overlay Preserved Across Updates**: `update_plot_options()` now extracts and re-injects existing mask overlay traces (including the colorbar) when only SNR/redshift filters or polygon switches change
- ✅ **Cluster Modal / Sidebar Consistency**: Mosaic cutout, HEALPix mask cutout, and CATRED rendering in the Cluster Analysis tab now use the same classification logic as the sidebar callbacks
- ✅ **CATRED Proximity Module Extracted**: Proximity detection logic and the glow-trace helper decoupled from `TraceCreator` into `cluster_visualization/src/visualization/catred_proximity.py`; `TraceCreator` now holds a single `CatredProximityDetector` instance instead of four scattered cache attributes

### **Current State: Enterprise-Grade Platform**
- ✅ **Multi-Layer Visualization**: Independent control of mosaics, masks, CATRED, cutouts, and cluster overlays
- ✅ **Advanced Matching Analysis**: Visual cluster cross-matching with geometric overlays
- ✅ **Interactive Cluster Analysis**: Comprehensive tools for detailed cluster investigation
- ✅ **Robust State Management**: Preserved traces and settings across all data operations
- ✅ **Background Progress**: Real percentage-based progress bars on all heavy callbacks via `diskcache`
- ✅ **Config Display**: Live active-configuration panel in the sidebar Configuration section for quick path inspection
- ✅ **Professional Documentation**: Comprehensive README reflecting sophisticated architecture
- ✅ **Trace Management**: Granular control over visibility and clearing of all overlay types

### **May 2026: Performance & UX Enhancements**
- ✅ **CL-tile Information Toggle**: New sidebar control to toggle tile-based coloring and MER tile polygon rendering
- ✅ **Tile Definition Caching**: In-memory caching of tile metadata JSON to eliminate repeated disk I/O (33% reduction in render time)
- ✅ **Matched-cluster ovals**: The switch's hint says it needs both catalogs (PZWAV and AMICO); the ovals follow the map as you pan and zoom
- ✅ **Optimized Polygon Rendering**: Conditional MER tile polygon rendering via smart logic
- ✅ **Smart Fallback Colors**: Algorithm-specific cluster colors when tile coloring disabled
- ✅ **Conditional Hovertemplates**: Dynamic hover text with optional tile ID suffix

### **October 2026: Sidebar Redesign & Incremental Apply**
- ✅ **Sidebar Regrouped**: Sections are now Catalog → Filters → Mask → Mosaic → Display → Configuration (moved last); matched clusters moved into Filters
- ✅ **Single Apply Filters Button**: One sticky "Apply filters" bar replaces the per-filter Apply buttons and the ovals "Render" button; it lists changed filters and pending controls show a "Not applied" tag. Filter switches, the richness radio and quality flags no longer redraw live
- ✅ **Range Filter Readouts**: Selected-range readout plus synced Min/Max inputs on every range slider; SNR shows only the selected algorithm's filter
- ✅ **Incremental Apply**: "Apply filters" runs in the main server process, rebuilds only the cluster traces (`TraceCreator.create_cluster_traces`) and patches them into the figure with `dash.Patch` (`MainPlotCallbacks._setup_apply_filters_callback`). Polygons, CATRED, mosaic and mask overlays stay in the browser. Tile colours and richness hover text are cached per loaded catalog
- ✅ **Overlay Preservation on Render**: Full **Re-render** now keeps CATRED, mosaic and mask overlay traces and cluster members
- ✅ **Incremental Re-render**: Re-render with the algorithm already on screen takes the same patch path as Apply filters (cluster traces only); first render, algorithm changes and renders after "Use this file" stay full background renders
- ✅ **Live Display Options Use Applied Filters**: Toggling a Display option no longer applies pending filter changes
- ✅ **Quiet, Responsive UI**: Gradients, emoji and perpetual animations removed; fixed-width sidebar column on desktop that stacks below 992 px
- ✅ **Figure-Size Logging Opt-In**: The full-figure JSON size log now runs only with `CLUSTERVIZ_LOG_FIGURE_SIZE=1` and `--log-level DEBUG`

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

---

## 📖 Detailed Feature Guides

For in-depth documentation on specific features and recent improvements, see the docs folder:

- **[Troubleshooting Guide](cluster_visualization/docs/TROUBLESHOOTING.md)** — Port conflicts, SSH tunnel issues, environment problems, performance
- **[SSH Tunnel Monitoring](cluster_visualization/docs/SSH_TUNNEL_MONITORING.md)** — Per-user port assignment, connection monitoring, startup messages
- **[Tile Caching & CL-tile Controls](cluster_visualization/docs/TILE_CACHING_AND_CONTROLS.md)** — Tile definition caching (30-40% faster renders), toggle control for MER polygons and tile colors
- **[Zoom-Based Oval Rendering](cluster_visualization/docs/ZOOM_BASED_OVAL_RENDERING.md)** — Matched cluster rendering with viewport zoom indicator, performance characteristics
- **[Cluster Analysis Guide](cluster_visualization/docs/CLUSTER_ANALYSIS_GUIDE.md)** — Cutouts, CATRED boxes, mask overlays, trace management
- **[Galaxy z Histogram](cluster_visualization/docs/GALAXY_Z_HISTOGRAM_GUIDE.md)** — PHZ_MEDIAN histogram of the galaxies in view with the selected cluster's Z_CLUSTER
- **[Configuration Guide](cluster_visualization/docs/CONFIGURATION_GUIDE.md)** — Setup and configuration options, including the `[view]` section
- **[View Modes](cluster_visualization/docs/VIEW_MODE_SWITCHING_GUIDE.md)** — Standard, Globe and Aladin views, globe ↔ map handoff
- **[Viewport Optimization](cluster_visualization/docs/VIEWPORT_OPTIMIZATION.md)** — Cluster culling, density map, CATRED clipping
- **[Disk Caching](cluster_visualization/docs/DISK_CACHING_IMPLEMENTATION.md)** — Parquet catalog and members caches, clearing the cache
- **[Mosaic Rendering](cluster_visualization/docs/MOSAIC_RENDERING_UPGRADE.md)** — Mosaic pipeline and RA/Dec resampling
- **[Complete Documentation](cluster_visualization/docs/README.md)** — Full feature reference with all technical details
- **[Usage Guide](cluster_visualization/docs/USAGE.md)** — Interactive feature walkthrough with current UI capabilities
```
