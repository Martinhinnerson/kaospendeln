"""
Simple wallet system for the Kaospendeln blockchain.

Uses Ed25519 keypairs for signing. Wallets are stored as JSON files.
Visitors can be anonymous (default) or create a named wallet.

Educational concepts:
- Public/private key cryptography
- Digital signatures
- Wallet addresses derived from public keys
"""

import hashlib
import json
from pathlib import Path
from typing import Optional

from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)

WALLETS_DIR = Path(__file__).parent / "wallets"
ANONYMOUS_ADDRESS = "Fenomenmagasinet"


def _ensure_wallets_dir():
    WALLETS_DIR.mkdir(exist_ok=True)


def address_from_public_key(public_key_bytes: bytes) -> str:
    """Derive a wallet address from a public key (first 8 chars of SHA-256)."""
    return hashlib.sha256(public_key_bytes).hexdigest()[:8]


class Wallet:
    """A simple Ed25519 wallet."""

    def __init__(self, private_key: Ed25519PrivateKey, name: str = ""):
        self._private_key = private_key
        self._public_key = private_key.public_key()
        self.name = name

        pub_bytes = self._public_key.public_bytes(Encoding.Raw, PublicFormat.Raw)
        self.address = address_from_public_key(pub_bytes)

    @classmethod
    def generate(cls, name: str = "") -> "Wallet":
        """Generate a new wallet with a fresh keypair."""
        private_key = Ed25519PrivateKey.generate()
        return cls(private_key, name=name)

    @classmethod
    def load(cls, address: str) -> Optional["Wallet"]:
        """Load a wallet from disk by address."""
        _ensure_wallets_dir()
        wallet_file = WALLETS_DIR / f"{address}.json"
        if not wallet_file.exists():
            return None

        data = json.loads(wallet_file.read_text())
        private_key_bytes = bytes.fromhex(data["private_key_hex"])
        private_key = Ed25519PrivateKey.from_private_bytes(private_key_bytes)
        return cls(private_key, name=data.get("name", ""))

    def save(self):
        """Persist wallet to disk."""
        _ensure_wallets_dir()
        private_bytes = self._private_key.private_bytes(
            Encoding.Raw, PrivateFormat.Raw, NoEncryption()
        )
        data = {
            "address": self.address,
            "name": self.name,
            "private_key_hex": private_bytes.hex(),
            "public_key_hex": self.public_key_hex,
        }
        wallet_file = WALLETS_DIR / f"{self.address}.json"
        wallet_file.write_text(json.dumps(data, indent=2))

    @property
    def public_key_hex(self) -> str:
        """Get the public key as hex string."""
        pub_bytes = self._public_key.public_bytes(Encoding.Raw, PublicFormat.Raw)
        return pub_bytes.hex()

    def sign(self, message: str) -> str:
        """Sign a message, return hex signature."""
        sig = self._private_key.sign(message.encode())
        return sig.hex()

    def verify(self, message: str, signature_hex: str) -> bool:
        """Verify a signature against this wallet's public key."""
        try:
            sig = bytes.fromhex(signature_hex)
            self._public_key.verify(sig, message.encode())
            return True
        except Exception:
            return False

    def to_public_dict(self) -> dict:
        """Public info (safe to share)."""
        return {
            "address": self.address,
            "name": self.name,
            "public_key": self.public_key_hex,
        }


def verify_signature(public_key_hex: str, message: str, signature_hex: str) -> bool:
    """Verify a signature using a public key (no wallet needed)."""
    try:
        pub_bytes = bytes.fromhex(public_key_hex)
        public_key = Ed25519PublicKey.from_public_bytes(pub_bytes)
        sig = bytes.fromhex(signature_hex)
        public_key.verify(sig, message.encode())
        return True
    except Exception:
        return False


def list_wallets() -> list[dict]:
    """List all saved wallets (public info only)."""
    _ensure_wallets_dir()
    wallets = []
    for f in WALLETS_DIR.glob("*.json"):
        try:
            data = json.loads(f.read_text())
            wallets.append({
                "address": data["address"],
                "name": data.get("name", ""),
                "public_key": data.get("public_key_hex", ""),
            })
        except (json.JSONDecodeError, KeyError):
            continue
    return wallets
