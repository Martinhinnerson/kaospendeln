import asyncio
import csv
import hashlib
import json
import os
import socket
import sqlite3
import sys
import time
from pathlib import Path

import serial
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from blockchain import Blockchain, get_rarity
from wallet import Wallet, list_wallets

app = FastAPI()

# Config
DEVICE_HOST = "192.168.0.1"
DEVICE_PORT = 1234
DEVICE_CONNECT_TIMEOUT = 3  # seconds
DEVICE_RETRY_INTERVAL = 3  # seconds
RECORDING_DURATION = 10  # seconds (matches original script)
BUTTON_BAUD = 115200
BUTTON_TRIGGER = "X001A[17]"
# Approximate data rate from device (points per second) — adjust if needed
DATA_RATE_HZ = 30
MAX_RECORDINGS = 50000  # keep last N recordings in memory (resets daily on restart)

# State
connected_clients: list[WebSocket] = []
recording_state = {"active": False, "start_time": 0.0, "duration": RECORDING_DURATION, "points": []}
recordings_history: list[dict] = []  # {id, points, duration, timestamp}
background_tasks: set[asyncio.Task] = set()
device_status = {"source": "camera", "connected": False}

# ---------------------------------------------------------------------------
# SQLite persistence
# ---------------------------------------------------------------------------
DB_PATH = Path(__file__).parent / "recordings.db"


def _init_db():
    """Create the recordings table if it doesn't exist."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS recordings (
            id TEXT PRIMARY KEY,
            points TEXT NOT NULL,
            duration REAL NOT NULL,
            timestamp REAL NOT NULL,
            point_count INTEGER NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS counters (
            key TEXT PRIMARY KEY,
            value INTEGER NOT NULL DEFAULT 0
        )
    """)
    conn.execute("INSERT OR IGNORE INTO counters (key, value) VALUES ('total_recordings', 0)")
    # Sync counter with actual recording count if it's behind
    count = conn.execute("SELECT COUNT(*) FROM recordings").fetchone()[0]
    conn.execute("UPDATE counters SET value = MAX(value, ?) WHERE key = 'total_recordings'", (count,))
    conn.commit()
    conn.close()


def _load_recordings():
    """Load all recordings from DB into memory."""
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        "SELECT id, points, duration, timestamp, point_count FROM recordings ORDER BY timestamp"
    ).fetchall()
    conn.close()
    for row in rows:
        recordings_history.append({
            "id": row[0],
            "points": json.loads(row[1]),
            "duration": row[2],
            "timestamp": row[3],
            "point_count": row[4],
        })
    # Trim to MAX_RECORDINGS (keep most recent)
    while len(recordings_history) > MAX_RECORDINGS:
        recordings_history.pop(0)
    print(f"Loaded {len(recordings_history)} recordings from database")


def _db_save(rec: dict):
    """Insert a recording into the database and increment total counter."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "INSERT OR IGNORE INTO recordings (id, points, duration, timestamp, point_count) VALUES (?, ?, ?, ?, ?)",
        (rec["id"], json.dumps(rec["points"]), rec["duration"], rec["timestamp"], rec["point_count"]),
    )
    conn.execute("UPDATE counters SET value = value + 1 WHERE key = 'total_recordings'")
    conn.commit()
    conn.close()


def _db_trim():
    """Remove oldest recordings beyond MAX_RECORDINGS."""
    conn = sqlite3.connect(DB_PATH)
    count = conn.execute("SELECT COUNT(*) FROM recordings").fetchone()[0]
    if count > MAX_RECORDINGS:
        conn.execute("""
            DELETE FROM recordings WHERE id IN (
                SELECT id FROM recordings ORDER BY timestamp LIMIT ?
            )
        """, (count - MAX_RECORDINGS,))
        conn.commit()
    conn.close()


_init_db()
_load_recordings()

# Blockchain instance
blockchain = Blockchain()


async def broadcast(message: dict):
    """Send a message to all connected WebSocket clients."""
    data = json.dumps(message)
    disconnected = []
    for ws in connected_clients:
        try:
            await ws.send_text(data)
        except Exception:
            disconnected.append(ws)
    for ws in disconnected:
        try:
            connected_clients.remove(ws)
        except ValueError:
            pass


async def handle_live_point(x: float, y: float, t: float | None = None):
    """Process a single device point and fan it out to connected clients."""
    if x == 0 and y == 0:
        return

    timestamp = t if t is not None else time.time()
    point = {"x": x, "y": y, "t": timestamp}
    await broadcast({"type": "live", "point": point})

    # If recording, buffer the point
    if recording_state["active"]:
        elapsed = timestamp - recording_state["start_time"]
        if elapsed <= recording_state["duration"]:
            recording_state["points"].append(point)
        else:
            recording_state["active"] = False
            rec_id = save_recording(recording_state["points"], recording_state["duration"])
            await broadcast({
                "type": "recording_complete",
                "id": rec_id,
                "points": recording_state["points"],
                "duration": recording_state["duration"]
            })
            # Attempt to mine a block
            block = blockchain.try_mine_block(
                recording_state["points"], rec_id
            )
            if block:
                await broadcast({
                    "type": "block_mined",
                    "block": block.to_dict(),
                    "stats": blockchain.get_stats(),
                    "rarity": get_rarity(rec_id),
                })
            else:
                await broadcast({
                    "type": "mining_failed",
                    "recording_id": rec_id,
                    "zeros_needed": blockchain.difficulty,
                    "zeros_found": rec_id.count('0'),
                    "rarity": get_rarity(rec_id),
                    "stats": blockchain.get_stats(),
                })
            recording_state["points"] = []


def _track_task(coro):
    """Create and retain a background task for graceful shutdown/reload."""
    task = asyncio.create_task(coro)
    background_tasks.add(task)
    task.add_done_callback(background_tasks.discard)
    return task


def device_status_message() -> dict:
    return {"type": "device_status", **device_status}


async def set_device_status(source: str, connected: bool):
    """Update the data source status and notify clients if it changed."""
    if device_status == {"source": source, "connected": connected}:
        return
    device_status.update(source=source, connected=connected)
    await broadcast(device_status_message())


def _enable_keepalive(sock: socket.socket):
    """Detect a silently dropped camera link (cable pulled, camera powered off)."""
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    for name, value in (("TCP_KEEPIDLE", 5), ("TCP_KEEPINTVL", 2), ("TCP_KEEPCNT", 3)):
        if hasattr(socket, name):
            sock.setsockopt(socket.IPPROTO_TCP, getattr(socket, name), value)


async def tcp_device_reader():
    """Connect to the pendulum tracking device and stream coordinates, retrying forever."""
    last_error = None
    while True:
        token_buffer = ""
        pending_values: list[float] = []
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(DEVICE_HOST, DEVICE_PORT), DEVICE_CONNECT_TIMEOUT
            )
            sock = writer.get_extra_info("socket")
            if sock is not None:
                _enable_keepalive(sock)
            print(f"Connected to device at {DEVICE_HOST}:{DEVICE_PORT}")
            last_error = None
            await set_device_status("camera", True)
            while True:
                data = await reader.read(4096)
                if not data:
                    break
                # Accept multiple framing styles from device output:
                # "(x,y)", "x,y", or raw whitespace-separated "x y x y ..."
                token_buffer += data.decode("utf-8", errors="ignore")
                normalized = token_buffer.replace("(", " ").replace(")", " ").replace(",", " ")
                parts = normalized.split()

                # Preserve an incomplete number token that may be cut across TCP packets.
                if normalized and not normalized[-1].isspace() and parts:
                    token_buffer = parts.pop()
                else:
                    token_buffer = ""

                parsed_values: list[float] = []
                for token in parts:
                    try:
                        parsed_values.append(float(token))
                    except ValueError:
                        continue

                if not parsed_values and not pending_values:
                    continue

                all_values = pending_values + parsed_values
                even_count = len(all_values) - (len(all_values) % 2)
                for i in range(0, even_count, 2):
                    await handle_live_point(all_values[i], all_values[i + 1])
                pending_values = all_values[even_count:]
            print("Device closed the connection")
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass
        except asyncio.CancelledError:
            break
        except (OSError, asyncio.TimeoutError) as e:
            error = str(e) or type(e).__name__
            if error != last_error:
                print(f"Device connection to {DEVICE_HOST}:{DEVICE_PORT} failed: {error}. "
                      f"Retrying every {DEVICE_RETRY_INTERVAL}s...")
                last_error = error
        await set_device_status("camera", False)
        await asyncio.sleep(DEVICE_RETRY_INTERVAL)


async def test_data_streamer():
    """Replay recordings/output.csv as if it were a live device stream."""
    csv_path = Path(__file__).parent / "recordings" / "output.csv"
    if not csv_path.exists():
        print("No test data found at recordings/output.csv")
        return

    pts = []
    with open(csv_path) as f:
        reader = csv.reader(f)
        for row in reader:
            try:
                x = float(row[0])
                y = float(row[1])
                if x == 0 and y == 0:
                    continue
                pts.append((x, y))
            except (ValueError, IndexError):
                pass

    print(f"Test mode: replaying {len(pts)} points from {csv_path.name}")
    interval = 1.0 / DATA_RATE_HZ

    while True:
        for x, y in pts:
            await handle_live_point(x, y)
            await asyncio.sleep(interval)
        # Loop back to beginning after full replay
        await asyncio.sleep(1)


def find_button_port():
    """Find the serial port for the hardware button."""
    ports = ["/dev/ttyUSB0", "/dev/ttyUSB1", "/dev/ttyACM0", "/dev/ttyACM1"]
    for p in ports:
        if os.path.exists(p):
            return p
    return None


async def start_recording(duration=None):
    """Start a recording session (called by button or web UI)."""
    if recording_state["active"]:
        return  # already recording
    recording_state["active"] = True
    recording_state["start_time"] = time.time()
    recording_state["duration"] = duration or RECORDING_DURATION
    recording_state["points"] = []
    await broadcast({
        "type": "recording_started",
        "duration": recording_state["duration"]
    })
    print(f"Recording started ({recording_state['duration']}s)")


def save_recording(points, duration):
    """Save a recording to history and return its ID (short hash of data)."""
    # Generate short hash from point data
    data_str = ",".join(f"{p['x']:.4f}{p['y']:.4f}" for p in points[:50])
    rec_id = hashlib.sha256(data_str.encode()).hexdigest()[:6]
    rec = {
        "id": rec_id,
        "points": points,
        "duration": duration,
        "timestamp": time.time(),
        "point_count": len(points),
    }
    recordings_history.append(rec)
    # Persist to SQLite
    _db_save(rec)
    # Trim oldest recordings if over limit
    if len(recordings_history) > MAX_RECORDINGS:
        recordings_history.pop(0)
        _db_trim()
    return rec_id


async def button_listener():
    """Listen for the hardware button press on serial port."""
    port = find_button_port()
    if not port:
        print("No button serial port found — hardware button disabled")
        return

    print(f"Listening for button on {port} @ {BUTTON_BAUD} baud")
    try:
        btn = serial.Serial(port, BUTTON_BAUD, timeout=0.1)
    except serial.SerialException as e:
        print(f"Could not open serial port {port}: {e}")
        return

    try:
        while True:
            # Run blocking serial read in a thread to not block the event loop
            line = await asyncio.to_thread(btn.readline)
            decoded = line.decode(errors="ignore").strip()
            if decoded == BUTTON_TRIGGER:
                print("Button pressed!")
                await start_recording()
            await asyncio.sleep(0.01)
    except Exception as e:
        print(f"Button listener error: {e}")
    finally:
        btn.close()


@app.on_event("startup")
async def startup():
    """Start the data source and button listener background tasks."""
    if simulator_requested():
        print("Starting in SIMULATOR mode (replaying CSV data)")
        device_status.update(source="simulator", connected=True)
        _track_task(test_data_streamer())
    else:
        print(f"Starting in LIVE mode (connecting to device at {DEVICE_HOST}:{DEVICE_PORT})")
        _track_task(tcp_device_reader())

    # Always try to start the button listener
    _track_task(button_listener())


@app.on_event("shutdown")
async def shutdown():
    """Cancel background tasks cleanly to avoid pending-task warnings on reload."""
    tasks = list(background_tasks)
    for task in tasks:
        task.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


def simulator_requested() -> bool:
    """The CSV simulator only runs on request, never as a fallback for a missing camera."""
    return "--test" in sys.argv or os.environ.get("KAOSPENDELN_SIMULATOR", "") not in ("", "0")


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    sent_status = device_status_message()
    await ws.send_text(json.dumps(sent_status))
    connected_clients.append(ws)
    try:
        if device_status_message() != sent_status:
            await ws.send_text(json.dumps(device_status_message()))
        while True:
            data = await ws.receive_text()
            msg = json.loads(data)
            if msg.get("action") == "record":
                duration = msg.get("duration")
                await start_recording(duration)
    except WebSocketDisconnect:
        connected_clients.remove(ws)


# Serve static files
static_dir = Path(__file__).parent / "static"
static_dir.mkdir(exist_ok=True)


@app.get("/")
async def root():
    return FileResponse(static_dir / "index.html")


@app.get("/favicon.ico")
async def favicon():
    favicon_path = static_dir / "favicon.svg"
    if favicon_path.exists():
        return FileResponse(favicon_path, media_type="image/svg+xml")
    return JSONResponse(content=None, status_code=204)


@app.get("/browse")
async def browse_page():
    return FileResponse(static_dir / "browse.html")


@app.get("/api/recordings")
async def api_recordings():
    """List all recordings (without full point data)."""
    return JSONResponse([{
        "id": r["id"],
        "duration": r["duration"],
        "timestamp": r["timestamp"],
        "point_count": r["point_count"],
    } for r in recordings_history])


@app.get("/api/total-count")
async def api_total_count():
    """Return the all-time total number of recordings."""
    conn = sqlite3.connect(DB_PATH)
    count = conn.execute("SELECT value FROM counters WHERE key = 'total_recordings'").fetchone()[0]
    conn.close()
    return JSONResponse({"total": count})


@app.delete("/api/recordings")
async def api_clear_recordings():
    """Delete all recordings from DB and memory."""
    recordings_history.clear()
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM recordings")
    conn.execute("UPDATE counters SET value = 0 WHERE key = 'total_recordings'")
    conn.commit()
    conn.close()
    return JSONResponse({"status": "cleared"})


@app.get("/api/recordings/{rec_id}")
async def api_recording_detail(rec_id: str):
    """Get a specific recording with full point data."""
    for r in recordings_history:
        if r["id"] == rec_id:
            return JSONResponse(r)
    return JSONResponse({"error": "not found"}, status_code=404)


# ---------------------------------------------------------------------------
# Blockchain routes
# ---------------------------------------------------------------------------

@app.get("/blockchain")
async def blockchain_page():
    return FileResponse(static_dir / "blockchain.html")


@app.get("/halloffame")
async def halloffame_page():
    return FileResponse(static_dir / "halloffame.html")


@app.get("/wallet")
async def wallet_page():
    return FileResponse(static_dir / "wallet.html")


@app.get("/api/blockchain")
async def api_blockchain():
    """Return the full chain."""
    chain_data = []
    for block in blockchain.chain:
        d = block.to_dict()
        d["rarity"] = get_rarity(block.recording_id)
        chain_data.append(d)
    return JSONResponse(chain_data)


@app.get("/api/blockchain/stats")
async def api_blockchain_stats():
    """Return blockchain statistics."""
    return JSONResponse(blockchain.get_stats())


@app.get("/api/blockchain/nfts")
async def api_blockchain_nfts():
    """Return all mined blocks as NFT data (excludes genesis)."""
    nfts = []
    for block in blockchain.chain:
        if block.index == 0:
            continue
        nfts.append({
            "recording_id": block.recording_id,
            "recording_hash": block.recording_hash,
            "block_index": block.index,
            "miner_address": block.miner_address,
            "timestamp": block.timestamp,
            "difficulty": block.difficulty,
            "rarity": get_rarity(block.recording_id),
        })
    return JSONResponse(nfts)


class DifficultyRequest(BaseModel):
    difficulty: int


@app.post("/api/blockchain/difficulty")
async def api_set_difficulty(req: DifficultyRequest):
    """Set the mining difficulty."""
    blockchain.set_difficulty(req.difficulty)
    return JSONResponse({"difficulty": blockchain.difficulty})


@app.delete("/api/blockchain")
async def api_reset_blockchain():
    """Reset the blockchain."""
    blockchain.reset()
    return JSONResponse({"status": "reset"})


# --- Wallet API ---

@app.get("/api/wallets")
async def api_wallets():
    """List all wallets (public info)."""
    return JSONResponse(list_wallets())


@app.get("/api/wallet/new")
async def api_wallet_new(name: str = ""):
    """Create a new wallet."""
    w = Wallet.generate(name=name)
    w.save()
    return JSONResponse(w.to_public_dict())


@app.get("/api/wallet/{address}/nfts")
async def api_wallet_nfts(address: str):
    """Get NFTs owned by a wallet address."""
    nfts = []
    for block in blockchain.chain:
        if block.recording_id == "genesis":
            continue
        if block.miner_address == address:
            nfts.append({
                "recording_id": block.recording_id,
                "block_index": block.index,
                "timestamp": block.timestamp,
                "rarity": get_rarity(block.recording_id),
                "hash": block.hash,
            })
    return JSONResponse(nfts)


app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
