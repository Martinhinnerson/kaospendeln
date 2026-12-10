# Kaospendeln — Fenomenmagasinet

An interactive museum exhibit where visitors swing a chaotic double pendulum, and the recorded motion is hashed into a personal blockchain. Built for [Fenomenmagasinet](https://fenomenmagasinet.se) in collaboration with SICK.

## Overview

A 2D camera (SICK Inspector83x) tracks the pendulum's reflector in real-time. Visitors press a button to record 10 seconds of motion, which is SHA-256 hashed into a 6-character ID. If the ID contains enough zeros (meets the difficulty target), a block is mined on a local proof-of-work blockchain and the visitor earns a unique NFT image of their pendulum trace.

Every recording has a rarity based on the number of zeros in its ID. Rarity and the Hall of Fame rankings are available without enabling the blockchain UI; the rankings include all retained recordings, with older recordings first when rarity is tied. The blockchain setting controls blockchain and NFT presentation, not server-side mining.

When blockchain mode is enabled, Hall of Fame cards also show the block number for mined recordings.

**Key components:**

| File | Purpose |
|------|---------|
| `server.py` | FastAPI/WebSocket backend — camera connection, recording, blockchain API |
| `blockchain.py` | Proof-of-Work blockchain with SQLite persistence, rarity system |
| `wallet.py` | Ed25519 wallet system (keypair generation, signing, addresses) |
| `tcp_client.py` | Low-level TCP client for testing camera communication |
| `static/` | Frontend — real-time visualization, wallet UI, blockchain explorer |

## Requirements

- Python ≥ 3.11
- [uv](https://docs.astral.sh/uv/) (recommended) or pip

## Setup & Run

```bash
# Install dependencies
uv sync

# Start the server (with hot-reload for development)
uv run uvicorn server:app --reload

# Or without uv:
pip install -r requirements.txt
uvicorn server:app --reload
```

The web UI is served at `http://localhost:8000`.

Run the focused UI tests with `node --test tests/ui.test.cjs` (requires Node.js).

### Hardware

In production the server connects to:
- **SICK Inspector83x camera** at `192.168.0.1:1234` (TCP, streams X/Y coordinates)
- **Arduino button** via serial (`/dev/ttyUSB*`, 115200 baud) to trigger recordings

The server keeps retrying the camera connection every 3 seconds, so a camera that is still booting (or whose network link comes up after the server starts) is picked up automatically. The header shows the camera status (`Kamera ansluten` / `Ingen kamera` / `Simulator`) next to the server connection status.

Without hardware, start the simulator explicitly. It replays `recordings/output.csv` instead of camera data and is never used as an automatic fallback:

```bash
KAOSPENDELN_SIMULATOR=1 uv run uvicorn server:app --reload
```

## Kiosk Installation (Ubuntu)

On the exhibit computer the server starts at boot as a systemd service, and Chromium opens the UI fullscreen after automatic login. Targets Ubuntu Desktop (GNOME/GDM).

```bash
# As the desktop user that should be logged in automatically (not root):
curl -LsSf https://astral.sh/uv/install.sh | sh   # if uv is missing
git clone <repo-url> ~/kaospendeln && cd ~/kaospendeln
deploy/install.sh
sudo reboot
```

Run `install.sh` from the desktop session (not over SSH) so the GNOME power/screen settings apply. The script:

- runs `uv sync` and installs Chromium (snap) if missing
- installs `/etc/systemd/system/kaospendeln.service` (`uvicorn` on `127.0.0.1:8000`, restarts on failure) and adds the user to `dialout` for the Arduino button
- installs `~/.config/autostart/kaospendeln-kiosk.desktop`, which runs [`deploy/kiosk.sh`](deploy/kiosk.sh): it waits until the server responds, then starts Chromium with `--kiosk`
- enables GDM automatic login for the current user
- disables screen blanking, screen lock, notification banners and suspend

Re-run `deploy/install.sh` after `git pull` to update; `deploy/install.sh --uninstall` removes the service, autostart entry and autologin.

Useful commands:

| Task | Command |
|------|---------|
| Server logs | `journalctl -u kaospendeln -f` |
| Restart server | `sudo systemctl restart kaospendeln` |
| Leave the kiosk window | `Alt+F4` |
| Start the kiosk manually | `deploy/kiosk.sh` |

Recommended manual settings: disable `Software & Updates` → automatic update prompts, and set the BIOS to power on after power loss.

## Generating Posters

The project includes printable A3 posters as HTML pages in `static/`:

- `poster.html` — General exhibit poster (chaos pendulum explanation)
- `blockchain-poster.html` — Blockchain technology poster

To render a poster to PNG:

```bash
npx --yes playwright screenshot \
  --viewport-size="1123,1587" \
  --full-page \
  "file://$(pwd)/static/blockchain-poster.html" \
  static/blockchain-poster.png
```

This requires Node.js and will auto-install Playwright + Chromium on first run.

## Project Structure

```
├── server.py                 # Main FastAPI application
├── blockchain.py             # Blockchain engine (PoW, blocks, rarity)
├── wallet.py                 # Ed25519 wallet management
├── tcp_client.py             # Camera TCP test client
├── deploy/                   # Ubuntu kiosk install (systemd service, Chromium autostart)
├── recordings.db             # SQLite database (auto-created)
├── static/
│   ├── index.html            # Main exhibit UI
│   ├── draw.js               # Real-time pendulum visualization
│   ├── blockchain.html       # Blockchain explorer
│   ├── wallet.html           # Wallet management UI
│   ├── halloffame.html       # Hall of fame / leaderboard
│   ├── browse.html           # Browse all recordings
│   ├── poster.html           # Printable chaos poster (A3)
│   ├── blockchain-poster.html # Printable blockchain poster (A3)
│   └── img/                  # Logos and assets
└── wallets/                  # Stored wallet JSON files
```