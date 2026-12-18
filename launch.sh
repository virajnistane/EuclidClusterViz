#!/bin/bash

# Cluster Visualization Project Launcher
# This script launches the main cluster visualization tools
#
# Usage:
#   ./launch.sh                              # Launch Dash app (default)
#   ./launch.sh --config /path/to/custom.ini # Launch with custom config
#   ./launch.sh --clear-cache                # Clear cached data and exit
#   ./launch.sh --test-dependencies          # Test dependencies only
#   ./launch.sh --help                       # Show help message

echo "=== Cluster Visualization Project ==="

# Parse command line arguments
CONFIG_ARG=""
TEST_DEPENDENCIES=false
SHOW_HELP=false
CLEAR_CACHE=false

while [[ $# -gt 0 ]]; do
    case $1 in
        --config)
            CONFIG_ARG="--config $2"
            echo "Using custom config: $2"
            shift 2
            ;;
        --test-dependencies)
            TEST_DEPENDENCIES=true
            shift
            ;;
        --clear-cache)
            CLEAR_CACHE=true
            shift
            ;;
        --help|-h)
            SHOW_HELP=true
            shift
            ;;
        --debug)
            CONFIG_ARG="$CONFIG_ARG --debug"
            shift
            ;;
        --log-level)
            CONFIG_ARG="$CONFIG_ARG --log-level $2"
            shift 2
            ;;
        *)
            echo "Unknown option: $1"
            echo "Use --help for usage information"
            exit 1
            ;;
    esac
done

# Show help if requested
if [ "$SHOW_HELP" = true ]; then
    echo ""
    echo "USAGE:"
    echo "  ./launch.sh [OPTIONS]"
    echo ""
    echo "OPTIONS:"
    echo "  --config FILE            Use custom configuration file"
    echo "  --clear-cache            Clear on-disk caches (~/.cache/clusterviz*) and exit (does not launch)"
    echo "  --test-dependencies      Test all dependencies and exit"
    echo "  --help, -h               Show this help message"
    echo "  --debug                  Run the app in debug mode with hot-reloading"
    echo "  --log-level LEVEL        Terminal log level: DEBUG, INFO (default), WARNING, ERROR"
    echo ""
    echo "EXAMPLES:"
    echo "  ./launch.sh"
    echo "    Launch the Dash application with default configuration"
    echo ""
    echo "  ./launch.sh --config /path/to/custom.ini"
    echo "    Launch with a custom configuration file"
    echo ""
    echo "  ./launch.sh --clear-cache"
    echo "    Remove cached data and exit without launching the app"
    echo ""
    echo "  ./launch.sh --test-dependencies"
    echo "    Test all Python dependencies and project structure"
    echo ""
    echo "  ./launch.sh --debug"
    echo "    Run the Dash application in debug mode with hot-reloading"
    echo ""
    echo "DESCRIPTION:"
    echo "  Launches the Euclid Cluster Visualization Dash application."
    echo "  The application provides interactive visualization of cluster"
    echo "  detection data with algorithm switching, filtering, and analysis tools."
    echo ""
    echo "  Features:"
    echo "    - Interactive cluster detection visualization"
    echo "    - Algorithm switching (PZWAV/AMICO/BOTH)"
    echo "    - SNR and redshift filtering"
    echo "    - CATRED high-resolution data integration"
    echo "    - Mosaic image overlays"
    echo "    - HEALPix mask visualization"
    echo "    - Cluster analysis tools (cutouts, PHZ plots)"
    echo ""
    exit 0
fi

if [ "$CLEAR_CACHE" = true ]; then
    CACHE_ROOT="${HOME}/.cache"
    echo "Clearing EuclidClusterViz caches in $CACHE_ROOT..."
    for cache_dir in "$CACHE_ROOT"/clusterviz "$CACHE_ROOT"/clusterviz_bg "$CACHE_ROOT"/clusterviz_state; do
        if [ -d "$cache_dir" ]; then
            rm -rf -- "$cache_dir" && echo "  ✓ Removed $cache_dir"
        fi
    done
    echo "Cache cleared."
    exit 0
fi

echo "Launching cluster visualization tools..."
echo ""

# Pass arguments to the actual launcher script

# Check if the cluster_visualization directory exists
if [ ! -d "cluster_visualization" ]; then
    echo "Error: cluster_visualization directory not found!"
    echo "Please run this script from the ClusterVisualization project root directory."
    exit 1
fi

# Change to the cluster_visualization directory and run the main launcher
cd cluster_visualization/scripts

# Check if the main launcher exists
if [ ! -f "launch.sh" ]; then
    echo "Error: Main launcher script not found!"
    echo "Expected: cluster_visualization/scripts/launch.sh"
    exit 1
fi

# Run the main launcher with any provided arguments
if [ "$TEST_DEPENDENCIES" = true ]; then
    ./launch.sh --test-dependencies $CONFIG_ARG
else
    ./launch.sh $CONFIG_ARG
fi
