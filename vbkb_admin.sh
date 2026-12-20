#!/bin/sh
# Administration page of the channels: vbkb_admin.sh [--no-browser] [--port N]
# Only reachable on this computer. Without a browser here: start it with a fixed port and
# forward the same port from your own computer, e.g. ssh -L 8765:127.0.0.1:8765 <user>@<host>,
# then run vbkb_admin.sh --no-browser --port 8765 and open the shown address there.
exec "$(dirname "$(readlink -f "$0")")/vbkb.sh" admin "$@"
