#!/bin/bash
#
# Start EuclidClusterViz on the cluster and use it in the browser on this computer.
# Run this script on YOUR OWN computer (not on the cluster):
#
#   bash clusterviz_connect.sh
#
# Your browser opens http://localhost:8050 when the app is ready. Keep this terminal open
# while you use the app. Options are passed on to the app's launcher, e.g.
# --config /path/on/the/cluster.ini
#
# To start it with a click instead:
#   macOS  double-click EuclidClusterViz.command, the same file under another name
#   Linux  run "bash clusterviz_connect.sh --install" once, then click EuclidClusterViz in the
#          applications menu
#
# Must also run with bash 3.2, the version of macOS.

# ---------------------------- Settings you may change ----------------------------
# Your login name on the cluster. Empty: the script asks once and remembers it.
CLUSTER_USER=""

# Your SSH key, if it is not one of the default ones (~/.ssh/id_ed25519, ~/.ssh/id_rsa...).
# Example: SSH_KEY="~/.ssh/my_cluster_key"
SSH_KEY=""

# Port on this computer. Change it if 8050 is already used here.
LOCAL_PORT=8050

# Open the browser when the app is ready: yes or no
OPEN_BROWSER=yes

CLUSTER_HOST="cca.in2p3.fr"
LAUNCHER="/sps/euclid/OU-LE3/CL/ial_workspace/workdir/utils_common/euclid_cluster_viz/launch_sif.sh"
# ---------------------------------------------------------------------------------

set -u

# Linux: copy this script and add it to the applications menu
install_menu_entry() {
    if [ "$(uname)" = Darwin ]; then
        echo "Not needed on macOS: double-click EuclidClusterViz.command instead."
        return 1
    fi
    local data="${XDG_DATA_HOME:-$HOME/.local/share}"
    local copy="$data/clusterviz/clusterviz_connect.sh"
    local entry="$data/applications/clusterviz.desktop"
    mkdir -p "$data/clusterviz" "$data/applications" || return 1
    if [ ! "$0" -ef "$copy" ]; then
        cp "$0" "$copy" || return 1
    fi
    chmod 755 "$copy"
    # In Exec, % starts a field code and is written %%
    cat > "$entry" << EOF || return 1
[Desktop Entry]
Type=Application
Name=EuclidClusterViz
Comment=Euclid cluster visualization on the cluster
Exec=env CLUSTERVIZ_CLICKED=1 bash "${copy//%/%%}"
Icon=applications-science
Terminal=true
Categories=Science;Astronomy;
EOF
    echo "Done. Click EuclidClusterViz in your applications menu to start it."
    echo "To remove it, delete these files:"
    echo "  $entry"
    echo "  $copy"
}

if [ "${1:-}" = "--install" ]; then
    install_menu_entry
    exit
fi

# Started with a click: the window may close with the script, so wait before that
watcher=""
finish() {
    [ -z "$watcher" ] || kill "$watcher" 2> /dev/null
    case "${CLUSTERVIZ_CLICKED:-}$0" in
        1*|*.command)
            echo ""
            read -r -p "Press Enter to close this window. " _
            ;;
    esac
}
trap finish EXIT

# The username and key path of the last login that worked. Never the password.
saved="${XDG_CONFIG_HOME:-$HOME/.config}/clusterviz/connect.conf"
save_settings() {
    mkdir -p "${saved%/*}" && printf 'CLUSTER_USER=%s\nSSH_KEY=%s\n' "$CLUSTER_USER" "$SSH_KEY" > "$saved"
} 2> /dev/null

if [ -f "$saved" ]; then
    while IFS='=' read -r name value; do
        case "$name" in
            CLUSTER_USER)
                if [ -z "$CLUSTER_USER" ] && [ -n "$value" ]; then
                    CLUSTER_USER="$value"
                    echo "Using the saved username $value (to change it, delete $saved)"
                fi
                ;;
            SSH_KEY)
                # A key that was moved or deleted since is ignored
                if [ -z "$SSH_KEY" ] && [ -f "$value" ]; then SSH_KEY="$value"; fi
                ;;
        esac
    done < "$saved"
fi

while [ -z "$CLUSTER_USER" ]; do
    read -r -p "Your username on $CLUSTER_HOST: " CLUSTER_USER || exit 1
done
if [[ ! "$CLUSTER_USER" =~ ^[A-Za-z0-9_][A-Za-z0-9._-]*$ ]]; then
    echo "Error: '$CLUSTER_USER' is not a valid username" >&2
    exit 1
fi

ssh_options=()
if [ -n "$SSH_KEY" ]; then
    SSH_KEY="${SSH_KEY/#\~/$HOME}"
    if [ ! -f "$SSH_KEY" ]; then
        echo "Error: SSH key not found: $SSH_KEY (see SSH_KEY at the top of $0)" >&2
        exit 1
    fi
    ssh_options=(-i "$SSH_KEY" -o IdentitiesOnly=yes)
fi

# A port that accepts a connection is already in use
if (exec 3<> "/dev/tcp/127.0.0.1/$LOCAL_PORT") 2> /dev/null; then
    echo "Error: port $LOCAL_PORT of this computer is already in use." >&2
    echo "Close the other EuclidClusterViz session, or change LOCAL_PORT at the top of $0" >&2
    exit 1
fi

# Can we log in without typing anything? BatchMode makes ssh fail instead of asking.
target="$CLUSTER_USER@$CLUSTER_HOST"
check_login() {
    problem="$(ssh ${ssh_options[@]+"${ssh_options[@]}"} -o BatchMode=yes -o ConnectTimeout=15 \
        -o LogLevel=ERROR "$target" true 2>&1 < /dev/null)"
}
echo "Connecting to $target ..."
if check_login; then
    echo "Logged in with your SSH key."
    save_settings
else
    case "$problem" in
        *"Permission denied"*|*"Too many authentication failures"*)
            # The keys of the SSH agent were just refused. Trying them again could use up the
            # server's login attempts before it asks for the password.
            ssh_options+=(-o IdentityAgent=none)
            echo ""
            echo "Login without a password did not work${SSH_KEY:+ with the key $SSH_KEY}."
            if [ -z "$SSH_KEY" ] && [ -t 0 ]; then
                echo "Do you have an SSH key for the cluster that is not a default one? Type its path,"
                echo "or just press Enter to use your password."
                while read -r -p "SSH key: " SSH_KEY && [ -n "$SSH_KEY" ]; do
                    SSH_KEY="${SSH_KEY/#\~/$HOME}"
                    [ ! -f "$SSH_KEY" ] || break
                    echo "File not found: $SSH_KEY"
                done
                if [ -n "$SSH_KEY" ]; then
                    ssh_options+=(-i "$SSH_KEY" -o IdentitiesOnly=yes)
                fi
            else
                echo "Hint: if you have an SSH key for the cluster that is not a default one, set its"
                echo "path in SSH_KEY at the top of this script:"
                echo "  $0"
            fi
            echo "Type your password (or the passphrase of your key) if asked below."
            echo ""
            ;;
        *"Host key verification failed"*)
            echo "This computer has not confirmed the identity of $CLUSTER_HOST yet. Read the"
            echo "message below, and answer the question if ssh asks one."
            echo ""
            ;;
        *)
            echo "Error: cannot connect to $target" >&2
            echo "$problem" >&2
            exit 1
            ;;
    esac
fi

remote_command="$LAUNCHER"
if [ "$#" -gt 0 ]; then
    remote_command+="$(printf ' %q' "$@")"
fi

url="http://localhost:$LOCAL_PORT"
open_browser() {
    if [ "$OPEN_BROWSER" != yes ]; then
        return
    elif [ "$(uname)" = Darwin ]; then
        open "$url"
    elif [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
        # A session of its own, so that closing this terminal does not close the browser
        setsid xdg-open "$url"
    fi
}

# The port accepts connections before the app runs: wait until a page really comes back.
# No time limit, the launcher may be waiting for an answer; it ends with this script.
if command -v curl > /dev/null; then
    (
        until curl -sf --noproxy localhost --max-time 10 -o /dev/null "$url"; do sleep 2; done
        save_settings
        open_browser
    ) < /dev/null > /dev/null 2>&1 &
    watcher=$!
    disown  # no "Terminated" message when it is stopped
fi

echo "When the app is ready, use it at $url"
echo "Keep this window open meanwhile: closing it stops the app."
echo ""
# The password, if needed, is asked by ssh itself; this script never sees it.
# LogLevel: without it ssh reports every try above that came before the app was ready.
ssh -t -o LogLevel=ERROR ${ssh_options[@]+"${ssh_options[@]}"} \
    -L "$LOCAL_PORT:/tmp/clusterviz-$CLUSTER_USER/app.sock" "$target" "$remote_command"
status=$?
echo ""
echo "EuclidClusterViz has stopped."
exit "$status"
