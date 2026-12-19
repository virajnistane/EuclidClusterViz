EuclidClusterViz: start the app on the cluster and use it in your browser
=========================================================================

You need a login on the cluster (cca.in2p3.fr). Nothing else has to be installed.

macOS
  1. Open Terminal and paste this line once (one single line):

curl -fL -o ~/Desktop/EuclidClusterViz.command https://raw.githubusercontent.com/virajnistane/EuclidClusterViz/main/cluster_visualization/scripts/clusterviz_connect.sh && chmod +x ~/Desktop/EuclidClusterViz.command

  2. Double-click EuclidClusterViz.command on your Desktop.
  To get the latest version later, paste the line again.

  You can also double-click the EuclidClusterViz.command that came with this file. If you
  downloaded it with a browser, macOS says "EuclidClusterViz.command" Not Opened, because
  the file is not registered with Apple. To allow it, once:
    - Click "Done" (not "Move to Bin").
    - Open System Settings > Privacy & Security, scroll down to the message about
      EuclidClusterViz.command and click "Open Anyway". Confirm with your Mac password.
  Or, without clicking, in a terminal in this folder:  bash clusterviz_connect.sh

Linux
  1. Open a terminal in this folder and run once:
       bash clusterviz_connect.sh --install
  2. Click EuclidClusterViz in your applications menu.
  Or, without installing:  bash clusterviz_connect.sh

Then, on both
  - Type your username on the cluster. It is remembered for the next time.
  - Type your password if asked. With an SSH key set up, it is not needed.
  - Choose a configuration file; Enter takes the default.
  - Your browser opens http://localhost:8050 when the app is ready.
  - Keep the terminal window open while you use the app. Closing it stops the app.

"Port 8050 is already in use": another EuclidClusterViz window is still open. Close it first.

To change the saved username or key, delete ~/.config/clusterviz/connect.conf
