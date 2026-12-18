#!/bin/bash
#
# Launch EuclidClusterViz from the Apptainer image (euclid_cluster_viz.sif).
#
# Standalone: copy this file next to euclid_cluster_viz.sif and run it from anywhere; the
# repository is not needed. Build the image with "make sif".
#
# Start it from your own computer, in one command, then open http://localhost:8050:
#   ssh -t -L 8050:/tmp/clusterviz-<username>/app.sock <username>@<cluster> "/path/to/launch_sif.sh"
#
# clusterviz_connect.sh does this for the user, and asks for the username.
#
# Usage:
#   ./launch_sif.sh                          # choose one of the .ini files next to this script
#   ./launch_sif.sh --config my_config.ini   # your own config (relative paths are fine)
#   ./launch_sif.sh --log-level DEBUG
#   ./launch_sif.sh --help-launcher          # this help; --help shows the app's options
#
# Environment:
#   CLUSTERVIZ_SIF    image to run (default: euclid_cluster_viz.sif next to this script)
#   CLUSTERVIZ_BIND   extra bind paths, comma-separated (e.g. /data,/scratch/$USER)
#   CLUSTERVIZ_*      other app variables (e.g. CLUSTERVIZ_LOG_LEVEL) pass through

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SIF="${CLUSTERVIZ_SIF:-$SCRIPT_DIR/euclid_cluster_viz.sif}"

if [ "${1:-}" = "--help-launcher" ]; then
    sed -n '2,/^$/s/^# \{0,1\}//p' "${BASH_SOURCE[0]}"
    exit 0
fi

if [ ! -f "$SIF" ]; then
    echo "Error: image not found: $SIF" >&2
    echo "Build it with 'make sif' or set CLUSTERVIZ_SIF=/path/to/euclid_cluster_viz.sif" >&2
    exit 1
fi

if command -v apptainer > /dev/null; then
    RUNTIME=apptainer
elif command -v singularity > /dev/null; then
    RUNTIME=singularity
else
    echo "Error: neither apptainer nor singularity is on PATH" >&2
    exit 1
fi

# Top-level directory of a path: /pbs/home/v/user -> /pbs
top_dir() {
    local rest="${1#/}"
    echo "/${rest%%/*}"
}

# Make --config absolute, so it resolves the same inside the container, and remember
# the file so it gets bound too.
args=()
config_file=""
expect_config=false
choose_config=true
for arg in "$@"; do
    case "$arg" in --config|--config=*|--help|-h) choose_config=false ;; esac
    if $expect_config; then
        arg="$(realpath -m -- "$arg")"
        config_file="$arg"
        expect_config=false
    elif [ "$arg" = "--config" ]; then
        expect_config=true
    elif [[ "$arg" == --config=* ]]; then
        arg="--config=$(realpath -m -- "${arg#--config=}")"
        config_file="${arg#--config=}"
    fi
    args+=("$arg")
done

# No --config: let the user choose one of the config files next to this script. Without
# a terminal, or without such files, the app uses the config baked into the image.
if $choose_config && [ -t 0 ]; then
    configs=()
    for file in "$SCRIPT_DIR"/*.ini; do
        if [ -f "$file" ]; then configs+=("$file"); fi
    done
    if [ "${#configs[@]}" -gt 0 ]; then
        echo "Configuration files:"
        echo "  0) default (built into the image)"
        for i in "${!configs[@]}"; do
            echo "  $((i + 1))) $(basename "${configs[$i]}")"
        done
        while true; do
            read -r -p "Choose a number [0]: " choice || exit 1
            choice="${choice:-0}"
            if [[ "$choice" =~ ^[0-9]{1,3}$ ]] && [ "$((10#$choice))" -le "${#configs[@]}" ]; then
                break
            fi
            echo "Please type a number from 0 to ${#configs[@]}."
        done
        choice=$((10#$choice))
        if [ "$choice" -gt 0 ]; then
            config_file="${configs[$((choice - 1))]}"
            args+=(--config "$config_file")
        fi
    fi
fi

# A whole top-level directory is bound only if the image does not use it itself
# (binding the host's /opt would hide the image's /opt/venv, for example).
home_bind="$(top_dir "$HOME")"
case "$home_bind" in
    /|/opt|/app|/usr|/etc|/bin|/sbin|/lib|/lib64|/var|/tmp|/proc|/sys|/dev|/run|/root)
        home_bind="$HOME" ;;
esac

# Bind what exists on this host, skipping paths an earlier bind already covers:
#   /sps         Euclid data
#   /cvmfs       Rich-CL parameters for the members "Magnitude limit" switch
#   $HOME (top)  disk caches in ~/.cache/clusterviz* (/pbs on CC-IN2P3, where $HOME
#                is not mounted into the container on its own)
#   config file  the --config file itself (not its directory, which may be /opt)
#   socket_dir   the folder of the socket the app listens on and SSH forwards to; bound
#                explicitly because some sites do not mount /tmp into containers. The app
#                checks that it belongs to the user.
socket_dir="/tmp/clusterviz-$(id -un)"
mkdir -p -m 700 "$socket_dir"
# Temporary files go there too: names in /tmp itself can clash with other users' files
export TMPDIR="$socket_dir"
binds=("$socket_dir")
for dir in /sps /cvmfs "$home_bind" ${config_file:+"$config_file"}; do
    [ -e "$dir" ] || continue
    covered=false
    for b in ${binds[@]+"${binds[@]}"}; do
        if [ "$dir" = "$b" ] || [[ "$dir" == "$b"/* ]]; then
            covered=true
        fi
    done
    $covered || binds+=("$dir")
done
if [ -n "${CLUSTERVIZ_BIND:-}" ]; then
    IFS=',' read -r -a extra <<< "$CLUSTERVIZ_BIND"
    binds+=("${extra[@]}")
fi
bind_list="$(IFS=,; echo "${binds[*]}")"

# The app prints this in its "run this on your own computer" command
export CLUSTERVIZ_LAUNCH_CMD="$SCRIPT_DIR/$(basename "${BASH_SOURCE[0]}")"

echo "EuclidClusterViz: $RUNTIME run $(basename "$SIF") (bind: $bind_list)"
exec "$RUNTIME" run --bind "$bind_list" "$SIF" ${args[@]+"${args[@]}"}
