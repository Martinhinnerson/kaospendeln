"""
Custom Proof-of-Work blockchain for Kaospendeln.

The "work" in this blockchain is physical: visitors swing a chaotic pendulum,
and the SHA-256 hash of the recorded coordinates serves as the block hash.
If it meets the difficulty target (e.g., ends in '0'), a block is mined.

Educational concepts demonstrated:
- Proof-of-Work: physical effort produces unpredictable hashes
- Difficulty targets: not every attempt succeeds
- Chain integrity: each block references the previous hash
- Immutability: tampering breaks the chain
- NFTs: unique digital assets (pendulum art) anchored to blocks
"""

import hashlib
import json
import sqlite3
import time
from dataclasses import asdict, dataclass
from math import comb
from pathlib import Path
from typing import Optional

DB_PATH = Path(__file__).parent / "recordings.db"

# Default difficulty: number of trailing hex zeros required
DEFAULT_DIFFICULTY = 1  # 1/16 chance ≈ 6.25%


@dataclass
class Block:
    index: int
    timestamp: float
    previous_hash: str
    recording_hash: str  # Full 64-char SHA-256 of recording data
    recording_id: str  # 6-char truncated hash (recording ID in DB)
    miner_address: str  # Wallet address or "anon0000"
    nft_image_path: Optional[str]  # Path to generated NFT image
    difficulty: int  # Difficulty when this block was mined

    @property
    def hash(self) -> str:
        """The block's hash is the 6-char recording_id (the visible work product)."""
        return self.recording_id

    def to_dict(self) -> dict:
        d = asdict(self)
        d["hash"] = self.hash
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Block":
        # Remove 'hash' key if present (it's a computed property)
        d = {k: v for k, v in d.items() if k != "hash"}
        return cls(**d)


def compute_recording_hash(points: list[dict]) -> str:
    """Compute the full SHA-256 hash from recording points (first 50 points)."""
    data_str = ",".join(f"{p['x']:.4f}{p['y']:.4f}" for p in points[:50])
    return hashlib.sha256(data_str.encode()).hexdigest()


def meets_difficulty(hash_hex: str, difficulty: int) -> bool:
    """Check if a hash meets the difficulty target (number of zeros in the ID)."""
    if difficulty <= 0:
        return True
    return hash_hex.count('0') >= difficulty


def _expected_attempts(difficulty: int) -> int:
    """Expected attempts per block for a given difficulty (binomial model, 6 hex chars)."""
    if difficulty <= 0:
        return 1
    # P(X >= d) where X ~ Binomial(6, 1/16)
    prob_gte = sum(comb(6, k) * (1/16)**k * (15/16)**(6-k) for k in range(difficulty, 7))
    return round(1 / prob_gte) if prob_gte > 0 else 999999


# ---------------------------------------------------------------------------
# Rarity system
# ---------------------------------------------------------------------------
RARITY_TIERS = [
    {"name": "Common", "zeros": 0, "color": "#8b949e", "bg": "#161b22"},
    {"name": "Uncommon", "zeros": 1, "color": "#3fb950", "bg": "#0d2818"},
    {"name": "Rare", "zeros": 2, "color": "#58a6ff", "bg": "#0c2d6b"},
    {"name": "Epic", "zeros": 3, "color": "#a371f7", "bg": "#2d1b69"},
    {"name": "Legendary", "zeros": 4, "color": "#f0b90b", "bg": "#3d2e00"},
    {"name": "Mythic", "zeros": 5, "color": "#ff6b6b", "bg": "#4a0e0e"},
]


def get_rarity(recording_id: str) -> dict:
    """Determine rarity tier based on total number of zeros in the 6-char recording ID."""
    zero_count = recording_id.count('0')
    # Find the highest matching tier
    tier = RARITY_TIERS[0]
    for t in RARITY_TIERS:
        if zero_count >= t["zeros"]:
            tier = t
    return {
        "name": tier["name"],
        "zeros": zero_count,
        "color": tier["color"],
        "bg": tier["bg"],
    }


class Blockchain:
    """A simple proof-of-work blockchain backed by SQLite."""

    def __init__(self, db_path: Path = DB_PATH, difficulty: int = DEFAULT_DIFFICULTY):
        self.db_path = db_path
        self.difficulty = difficulty
        self.chain: list[Block] = []
        self.total_attempts = 0  # Total recording attempts since genesis
        self._init_db()
        self._load_chain()

    def _init_db(self):
        """Create blockchain tables."""
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS blocks (
                idx INTEGER PRIMARY KEY,
                timestamp REAL NOT NULL,
                previous_hash TEXT NOT NULL,
                recording_hash TEXT NOT NULL,
                recording_id TEXT NOT NULL,
                miner_address TEXT NOT NULL,
                nft_image_path TEXT,
                difficulty INTEGER NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS blockchain_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        conn.execute(
            "INSERT OR IGNORE INTO blockchain_meta (key, value) VALUES ('total_attempts', '0')"
        )
        conn.execute(
            "INSERT OR IGNORE INTO blockchain_meta (key, value) VALUES ('difficulty', ?)",
            (str(self.difficulty),),
        )
        conn.commit()
        conn.close()

    def _load_chain(self):
        """Load the full chain from SQLite."""
        conn = sqlite3.connect(self.db_path)
        rows = conn.execute(
            "SELECT idx, timestamp, previous_hash, recording_hash, recording_id, "
            "miner_address, nft_image_path, difficulty FROM blocks ORDER BY idx"
        ).fetchall()

        # Load metadata
        meta = conn.execute("SELECT key, value FROM blockchain_meta").fetchall()
        conn.close()

        meta_dict = dict(meta)
        self.total_attempts = int(meta_dict.get("total_attempts", "0"))
        self.difficulty = int(meta_dict.get("difficulty", str(DEFAULT_DIFFICULTY)))

        self.chain = []
        for row in rows:
            self.chain.append(Block(
                index=row[0],
                timestamp=row[1],
                previous_hash=row[2],
                recording_hash=row[3],
                recording_id=row[4],
                miner_address=row[5],
                nft_image_path=row[6],
                difficulty=row[7],
            ))

        # Create genesis block if chain is empty
        if not self.chain:
            self._create_genesis()

    def _create_genesis(self):
        """Create the genesis (first) block."""
        genesis = Block(
            index=0,
            timestamp=time.time(),
            previous_hash="000000",
            recording_hash="000000",
            recording_id="000000",
            miner_address="system",
            nft_image_path=None,
            difficulty=0,
        )
        self.chain.append(genesis)
        self._db_save_block(genesis)

    def _db_save_block(self, block: Block):
        """Persist a block to SQLite."""
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "INSERT OR REPLACE INTO blocks "
            "(idx, timestamp, previous_hash, recording_hash, recording_id, "
            "miner_address, nft_image_path, difficulty) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                block.index,
                block.timestamp,
                block.previous_hash,
                block.recording_hash,
                block.recording_id,
                block.miner_address,
                block.nft_image_path,
                block.difficulty,
            ),
        )
        conn.commit()
        conn.close()

    def _db_update_meta(self, key: str, value: str):
        """Update a metadata value."""
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "INSERT OR REPLACE INTO blockchain_meta (key, value) VALUES (?, ?)",
            (key, value),
        )
        conn.commit()
        conn.close()

    @property
    def last_block(self) -> Block:
        return self.chain[-1]

    @property
    def length(self) -> int:
        return len(self.chain)

    def register_attempt(self):
        """Register a mining attempt (recording that didn't meet difficulty)."""
        self.total_attempts += 1
        self._db_update_meta("total_attempts", str(self.total_attempts))

    def try_mine_block(
        self,
        points: list[dict],
        recording_id: str,
        miner_address: str = "anon0000",
    ) -> Optional[Block]:
        """
        Attempt to mine a block from a recording.

        Mining difficulty is checked against the 6-char recording ID (the visible
        hash the user sees), so visitors can directly see why their ID qualifies.

        Returns the new Block if the recording_id meets difficulty, None otherwise.
        """
        self.total_attempts += 1
        self._db_update_meta("total_attempts", str(self.total_attempts))

        recording_hash = compute_recording_hash(points)

        if not meets_difficulty(recording_id, self.difficulty):
            return None

        # Success! Create a new block
        block = Block(
            index=self.length,
            timestamp=time.time(),
            previous_hash=self.last_block.hash,
            recording_hash=recording_hash,
            recording_id=recording_id,
            miner_address=miner_address,
            nft_image_path=None,  # Set later by image generator
            difficulty=self.difficulty,
        )
        self.chain.append(block)
        self._db_save_block(block)
        return block

    def set_nft_image(self, block_index: int, image_path: str):
        """Set the NFT image path for a mined block."""
        if 0 < block_index < len(self.chain):
            self.chain[block_index].nft_image_path = image_path
            conn = sqlite3.connect(self.db_path)
            conn.execute(
                "UPDATE blocks SET nft_image_path = ? WHERE idx = ?",
                (image_path, block_index),
            )
            conn.commit()
            conn.close()

    def set_difficulty(self, difficulty: int):
        """Update the mining difficulty. 0=every recording mines, max 5 (IDs are 6 hex chars)."""
        self.difficulty = max(0, min(difficulty, 5))  # Clamp 0-5
        self._db_update_meta("difficulty", str(self.difficulty))

    def reset(self):
        """Reset the blockchain: delete all blocks and start fresh with a new genesis."""
        conn = sqlite3.connect(self.db_path)
        conn.execute("DELETE FROM blocks")
        conn.execute("INSERT OR REPLACE INTO blockchain_meta (key, value) VALUES ('total_attempts', '0')")
        conn.commit()
        conn.close()
        self.chain = []
        self.total_attempts = 0
        self._create_genesis()

    def validate_chain(self) -> tuple[bool, str]:
        """Validate the entire chain. Returns (is_valid, error_message)."""
        if not self.chain:
            return False, "Chain is empty"

        for i in range(1, len(self.chain)):
            block = self.chain[i]
            prev = self.chain[i - 1]

            # Check previous hash linkage
            if block.previous_hash != prev.hash:
                return False, f"Block {i}: previous_hash mismatch"

            # Check difficulty was met at time of mining (zeros in the 6-char ID)
            if not meets_difficulty(block.recording_id, block.difficulty):
                return False, f"Block {i}: recording_id doesn't meet difficulty {block.difficulty}"

        return True, "Chain is valid"

    def get_stats(self) -> dict:
        """Get blockchain statistics."""
        block_count = self.length - 1  # Exclude genesis
        success_rate = (block_count / self.total_attempts * 100) if self.total_attempts > 0 else 0

        # Average time between blocks
        avg_block_time = 0.0
        if block_count >= 2:
            times = [b.timestamp for b in self.chain[1:]]
            intervals = [times[i] - times[i - 1] for i in range(1, len(times))]
            avg_block_time = sum(intervals) / len(intervals) if intervals else 0

        return {
            "block_count": block_count,
            "total_attempts": self.total_attempts,
            "difficulty": self.difficulty,
            "success_rate_percent": round(success_rate, 2),
            "avg_block_time_seconds": round(avg_block_time, 1),
            "chain_valid": self.validate_chain()[0],
            "last_block_hash": self.last_block.hash[:16] + "...",
            "expected_attempts_per_block": _expected_attempts(self.difficulty),
        }

    def get_nfts(self) -> list[dict]:
        """Get all NFTs (blocks excluding genesis)."""
        return [
            {
                "block_index": b.index,
                "recording_id": b.recording_id,
                "recording_hash": b.recording_hash,
                "miner_address": b.miner_address,
                "timestamp": b.timestamp,
                "image_path": f"nfts/block/{b.index}.png",
                "trail_path": f"nfts/block/{b.index}/trail.png",
                "rarity": get_rarity(b.recording_id),
            }
            for b in self.chain[1:]  # Skip genesis
        ]

    def get_chain_display(self) -> list[dict]:
        """Get the chain in display-friendly format."""
        chain = []
        for b in self.chain:
            d = b.to_dict()
            d["rarity"] = get_rarity(b.recording_id)
            if b.index > 0:
                d["nft_image_path"] = f"nfts/block/{b.index}.png"
            chain.append(d)
        return chain
