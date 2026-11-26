"""Bot wallet loading/creation.

The bot signs its own transactions, so it needs a private key. Use a DEDICATED wallet
with limited funds — never your main Phantom wallet. You can import the bot wallet into
Phantom (Add account -> Import private key) to watch it and withdraw at any time.

The key is read from, in order:
  * env ``SOLANA_PRIVATE_KEY`` — base58 string (the format Phantom exports/imports)
  * env ``SOLANA_KEYPAIR_PATH`` — path to a solana-keygen JSON file (array of 64 ints)
  * ``~/.config/crypto-ai/bot-keypair.json``

The secret is never logged or printed by this module.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

DEFAULT_KEYPAIR_PATH = Path.home() / ".config" / "crypto-ai" / "bot-keypair.json"


def load_keypair():
    from solders.keypair import Keypair

    secret = os.environ.get("SOLANA_PRIVATE_KEY")
    if secret:
        return Keypair.from_base58_string(secret.strip())
    path = Path(os.environ.get("SOLANA_KEYPAIR_PATH", DEFAULT_KEYPAIR_PATH)).expanduser()
    if not path.exists():
        raise FileNotFoundError(
            f"No bot wallet found. Create one with `crypto-ai wallet new` or set SOLANA_PRIVATE_KEY "
            f"(looked for {path}).")
    mode = path.stat().st_mode
    if mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise PermissionError(f"{path} is readable by other users; run: chmod 600 {path}")
    return Keypair.from_bytes(bytes(json.loads(path.read_text())))


def create_keypair(path: Path = DEFAULT_KEYPAIR_PATH, overwrite: bool = False):
    from solders.keypair import Keypair

    path = Path(path).expanduser()
    if path.exists() and not overwrite:
        raise FileExistsError(f"{path} already exists; refusing to overwrite a wallet")
    path.parent.mkdir(parents=True, exist_ok=True)
    kp = Keypair()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(list(bytes(kp)), fh)
    return kp
