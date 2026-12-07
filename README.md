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

Without hardware connected, the server still runs and serves the UI (useful for development).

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