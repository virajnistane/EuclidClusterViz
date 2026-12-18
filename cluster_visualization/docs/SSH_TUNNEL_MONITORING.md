# SSH Tunnel Connection Monitoring

## Overview

The app listens on a private socket file on the cluster and is used through an SSH tunnel. It watches for the first browser connection and explains what to do if none arrives.

**For setup instructions, see [README.md — Quick Remote Access Setup](https://github.com/virajnistane/EuclidClusterViz/blob/main/README.md#quick-remote-access-setup).**

## Per-User Socket

```
/tmp/clusterviz-<username>/app.sock
```

- The path contains the login name, so users never collide and have no port number to look up
- The folder has mode `0700`: nobody else on the node can reach the app
- The app refuses to start if the folder is a symlink or belongs to another user
- A EuclidClusterViz the same user left running on that node is stopped and replaced; any other program is left alone

One command opens the tunnel and starts the app, so both are always on the same login node:
```bash
ssh -t -L 8050:/tmp/clusterviz-<username>/app.sock <username>@cca.in2p3.fr "/sps/euclid/OU-LE3/CL/ial_workspace/workdir/utils_common/euclid_cluster_viz/launch_sif.sh"
```
`http://localhost:8050` works as a permanent bookmark.

## Messages

### Startup
```
  Open in the browser on your own computer:  http://localhost:8050

  Page does not load? This session has no SSH tunnel. Stop the app (Ctrl+C)
  and run this one command on your own computer:

  ssh -t -L 8050:/tmp/clusterviz-alice/app.sock alice@cca.in2p3.fr "/path/to/launch_sif.sh"
```

### First browser connection
```
First browser connected: the SSH tunnel works
```

### No connection after 1 minute
```
⚠️  No browser has connected yet
   App has been running for 1.0 minutes
```
followed by the same instructions as at startup.

## Technical Implementation

- `utils/app_socket.py`: socket path, folder checks, replacing an earlier instance
- `core/app.py`: `run()` serves Dash on `unix://<path>`; `access_command()` builds the printed command
- `launch_sif.sh` sets `CLUSTERVIZ_LAUNCH_CMD`, so the app running inside the image prints the launcher's path on the cluster
- Flask `before_request` middleware records browser connections (filters Mozilla/Chrome/Safari/Firefox)
- `ConnectionMonitor` daemon thread checks every 10 seconds and stops with the server
