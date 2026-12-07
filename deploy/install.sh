#!/usr/bin/env bash
# Sets up an Ubuntu (GNOME) computer to run Kaospendeln as a kiosk at boot.
# Run as the desktop user that should be logged in automatically, not as root.
#
#   deploy/install.sh              install / update
#   deploy/install.sh --uninstall  remove service, autostart entry and autologin
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KIOSK_USER="$(id -un)"
SERVICE=/etc/systemd/system/kaospendeln.service
AUTOSTART="$HOME/.config/autostart/kaospendeln-kiosk.desktop"
GDM_CONF=/etc/gdm3/custom.conf
SUDO="sudo -A"
[ -n "${SUDO_ASKPASS:-}" ] || SUDO="sudo"

if [ "$(id -u)" -eq 0 ]; then
    echo "Run as the kiosk user, not root (sudo is used where needed)." >&2
    exit 1
fi

set_autologin() {
    [ -f "$GDM_CONF" ] || { echo "Skipping autologin: $GDM_CONF not found (not GDM?)"; return; }
    $SUDO sed -i '/^#\?\s*AutomaticLogin\(Enable\)\?\s*=/d' "$GDM_CONF"
    if [ "$1" = on ]; then
        $SUDO sed -i "/^\[daemon\]/a AutomaticLoginEnable=true\nAutomaticLogin=$KIOSK_USER" "$GDM_CONF"
    fi
}

if [ "${1:-}" = "--uninstall" ]; then
    $SUDO systemctl disable --now kaospendeln.service 2>/dev/null || true
    $SUDO rm -f "$SERVICE"
    $SUDO systemctl daemon-reload
    rm -f "$AUTOSTART"
    set_autologin off
    echo "Uninstalled. Power/screen settings were left unchanged."
    exit 0
fi

UV="$(command -v uv || true)"
if [ -z "$UV" ]; then
    echo "uv not found. Install it: curl -LsSf https://astral.sh/uv/install.sh | sh" >&2
    exit 1
fi

echo "==> Installing system packages"
command -v curl >/dev/null || $SUDO apt-get install -y curl
if ! command -v chromium >/dev/null && ! command -v chromium-browser >/dev/null; then
    $SUDO snap install chromium
fi

echo "==> Syncing Python environment"
(cd "$REPO_DIR" && "$UV" sync --frozen)

echo "==> Installing systemd service"
sed -e "s|@USER@|$KIOSK_USER|" -e "s|@REPO_DIR@|$REPO_DIR|" -e "s|@UV@|$UV|" \
    "$REPO_DIR/deploy/kaospendeln.service" | $SUDO tee "$SERVICE" >/dev/null
$SUDO usermod -aG dialout "$KIOSK_USER"
$SUDO systemctl daemon-reload
$SUDO systemctl enable kaospendeln.service
$SUDO systemctl restart kaospendeln.service

echo "==> Installing Chromium kiosk autostart"
chmod +x "$REPO_DIR/deploy/kiosk.sh"
mkdir -p "$(dirname "$AUTOSTART")"
sed "s|@REPO_DIR@|$REPO_DIR|" "$REPO_DIR/deploy/kaospendeln-kiosk.desktop" > "$AUTOSTART"

echo "==> Enabling automatic login for $KIOSK_USER"
set_autologin on

echo "==> Disabling screen blanking, lock and suspend"
{
    gsettings set org.gnome.desktop.session idle-delay 0
    gsettings set org.gnome.desktop.screensaver lock-enabled false
    gsettings set org.gnome.desktop.notifications show-banners false
    gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 'nothing'
    gsettings set org.gnome.settings-daemon.plugins.power idle-dim false
} || echo "WARNING: gsettings failed; run the script from the desktop session to apply these."

echo
echo "Done. Reboot to verify: the pendulum UI should open fullscreen after login."
echo "Server logs: journalctl -u kaospendeln -f"
