"""Tiny JSON-over-HTTP helper with retry/backoff (stdlib only)."""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
from typing import Any

log = logging.getLogger(__name__)
USER_AGENT = "crypto-ai/0.1"


def request_json(url: str, body: Any | None = None, retries: int = 5, timeout: float = 30.0,
                 backoff: float = 2.0) -> Any:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            retryable = exc.code == 429 or exc.code >= 500
            if not retryable or attempt == retries:
                detail = exc.read().decode(errors="replace")[:300]
                raise RuntimeError(f"HTTP {exc.code} from {url.split('?')[0]}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt == retries:
                raise
            log.debug("network error %s, retrying", exc)
        wait = backoff * (2 ** attempt)
        log.info("rate limited / transient error on %s, retry in %.0fs", url.split("?")[0], wait)
        time.sleep(wait)
    raise AssertionError("unreachable")
