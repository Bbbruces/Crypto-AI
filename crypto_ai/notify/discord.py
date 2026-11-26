"""Discord notifications through a channel webhook.

Create one in Discord: Channel settings -> Integrations -> Webhooks -> New webhook,
copy the URL and export it as ``DISCORD_WEBHOOK_URL``. Treat the URL as a secret:
anyone who has it can post in your channel. It is never logged.

Sending never raises: a notification problem must not stop the trading loop.
"""

from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.request
from typing import Any

log = logging.getLogger(__name__)

COLORS = {"buy": 0x2ECC71, "sell": 0xE74C3C, "warning": 0xF39C12, "error": 0x992D22, "info": 0x5865F2}


class NullNotifier:
    enabled = False

    def send(self, title: str, description: str = "", level: str = "info",
             fields: dict[str, Any] | None = None, mention: bool = False) -> bool:
        return False


class DiscordNotifier:
    enabled = True

    def __init__(self, webhook_url: str, username: str = "Crypto-AI", mention: str = "",
                 timeout: float = 10.0):
        if not webhook_url.startswith("https://"):
            raise ValueError("Discord webhook URL must start with https://")
        self.url = webhook_url
        self.username = username
        self.mention = mention
        self.timeout = timeout

    def send(self, title: str, description: str = "", level: str = "info",
             fields: dict[str, Any] | None = None, mention: bool = False) -> bool:
        embed: dict[str, Any] = {"title": title[:256], "description": description[:4000],
                                 "color": COLORS.get(level, COLORS["info"]),
                                 "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        if fields:
            embed["fields"] = [{"name": str(k)[:256], "value": str(v)[:1024], "inline": True}
                               for k, v in list(fields.items())[:25]]
        body: dict[str, Any] = {"username": self.username, "embeds": [embed],
                                "allowed_mentions": {"parse": ["roles", "users"]}}
        if mention and self.mention:
            body["content"] = self.mention
        data = json.dumps(body).encode()
        for attempt in range(3):
            req = urllib.request.Request(self.url, data=data, headers={
                "Content-Type": "application/json", "User-Agent": "crypto-ai/0.1"})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout):
                    return True
            except urllib.error.HTTPError as exc:
                if exc.code == 429 and attempt < 2:
                    try:
                        wait = float(json.loads(exc.read()).get("retry_after", 1.0))
                    except Exception:
                        wait = 1.0
                    time.sleep(min(wait, 10.0))
                    continue
                log.warning("Discord notification failed: HTTP %s", exc.code)
                return False
            except Exception as exc:  # network errors
                log.warning("Discord notification failed: %s", type(exc).__name__)
                return False
        return False


def notifier_from_env(mention: str = "") -> DiscordNotifier | NullNotifier:
    url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if not url:
        return NullNotifier()
    return DiscordNotifier(url, mention=mention)
