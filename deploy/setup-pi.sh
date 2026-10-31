#!/bin/sh
# One-time setup on a freshly flashed Raspberry Pi OS Lite (Trixie).
# Usage, as the normal user (not root):
#   curl -fsSL <raw url of this file> | sh -s -- <git repo url>
set -eu

REPO_URL="${1:?usage: setup-pi.sh <git repo url>}"
DIR="$HOME/pi-games"

echo "==> System packages (git + the GPU libraries SDL needs for KMS/DRM)"
sudo apt-get update -q
sudo apt-get install -y -q git libdrm2 libgbm1 libegl1 libgles2

echo "==> uv (Python package manager)"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"

echo "==> Code"
[ -d "$DIR/.git" ] || git clone --branch stable "$REPO_URL" "$DIR"
cd "$DIR"
uv sync --frozen --no-dev

echo "==> Access to the display and input devices without root"
sudo usermod -aG video,render,input "$USER"

echo "==> Let the console power off / restart the Pi (Settings), and nothing else as root"
echo "$USER ALL=(root) NOPASSWD: /usr/bin/systemctl poweroff, /usr/bin/systemctl reboot" \
  | sudo tee /etc/sudoers.d/pi-games >/dev/null
sudo chmod 440 /etc/sudoers.d/pi-games
sudo visudo -cf /etc/sudoers.d/pi-games

echo "==> Boot straight into the console"
sed -e "s|@USER@|$USER|g" -e "s|@DIR@|$DIR|g" deploy/pi-games.service \
  | sudo tee /etc/systemd/system/pi-games.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl disable getty@tty1.service
sudo systemctl enable pi-games.service

echo "==> Done. Reboot to start: sudo reboot"
echo "    Logs: journalctl -u pi-games -f   (SSH still works as usual)"
