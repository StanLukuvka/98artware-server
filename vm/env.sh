# Source on the server before running art98:  . ~/art98/env.sh
export ART98_ENGINE="$HOME/art98/bin/docker"
# The VM's Unix socket lives under here. /run/user/1001 is removed when the last
# SSH session logs out, so use a folder that persists.
export XDG_RUNTIME_DIR="$HOME/art98/run"
mkdir -p -m 700 "$XDG_RUNTIME_DIR"
export PATH="$HOME/.local/bin:$PATH"
cd "$HOME/art98/repo"
