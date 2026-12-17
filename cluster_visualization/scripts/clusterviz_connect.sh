#!/bin/bash
#
# Start ClusterViz on the cluster and use it in the browser on this computer.
# Run this script on YOUR OWN computer (not on the cluster):
#
#   bash clusterviz_connect.sh
#
# Then open http://localhost:8050 and keep this terminal open while you use the app.
# Options are passed on to the app's launcher, e.g. --config /path/on/the/cluster.ini

# ---------------------------- Settings you may change ----------------------------
# Your login name on the cluster. Empty: the script asks for it.
CLUSTER_USER=""

# Your SSH key, if it is not one of the default ones (~/.ssh/id_ed25519, ~/.ssh/id_rsa...).
# Example: SSH_KEY="~/.ssh/my_cluster_key"
SSH_KEY=""

# Port on this computer. Change it if 8050 is already used here.
LOCAL_PORT=8050

CLUSTER_HOST="cca.in2p3.fr"
LAUNCHER="/sps/euclid/OU-LE3/CL/ial_workspace/workdir/utils_common/euclid_cluster_viz/launch_sif.sh"
# ---------------------------------------------------------------------------------

set -u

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
    echo "Close the other ClusterViz session, or change LOCAL_PORT at the top of $0" >&2
    exit 1
fi

# Can we log in without typing anything? BatchMode makes ssh fail instead of asking.
target="$CLUSTER_USER@$CLUSTER_HOST"
echo "Connecting to $target ..."
if problem="$(ssh ${ssh_options[@]+"${ssh_options[@]}"} -o BatchMode=yes -o ConnectTimeout=15 \
    -o LogLevel=ERROR "$target" true 2>&1 < /dev/null)"; then
    echo "Logged in with your SSH key."
else
    case "$problem" in
        *"Permission denied"*|*"Too many authentication failures"*)
            # The keys of the SSH agent were just refused. Trying them again could use up the
            # server's login attempts before it asks for the password.
            ssh_options+=(-o IdentityAgent=none)
            echo ""
            echo "Login without a password did not work${SSH_KEY:+ with the key $SSH_KEY}."
            echo "Type your password (or the passphrase of your key) when asked below."
            echo ""
            echo "Hint: if you have an SSH key for the cluster that is not a default one, set its"
            echo "path in SSH_KEY at the top of this script:"
            echo "  $0"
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

echo "When the app has started, open http://localhost:$LOCAL_PORT"
echo ""
# The password, if needed, is asked by ssh itself; this script never sees it
exec ssh -t ${ssh_options[@]+"${ssh_options[@]}"} \
    -L "$LOCAL_PORT:/tmp/clusterviz-$CLUSTER_USER/app.sock" "$target" "$remote_command"
