#!/bin/sh
# Started by systemd on the Pi. Syncs dependencies (a no-op unless an update
# changed uv.lock, and it doesn't need the network then), then runs the console.
set -eu
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"
uv sync --frozen --no-dev --quiet
exec .venv/bin/pigames --fullscreen
