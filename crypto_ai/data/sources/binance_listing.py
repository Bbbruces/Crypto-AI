"""Which symbols EVER existed on Binance (including delisted ones), from the public S3 listing
of Binance Public Data (data.binance.vision). Read only, no account.

The point-in-time universe (``research/universe_pit.py``) needs the full history of listings
and delistings; the exchange API only returns symbols that trade today (survivorship bias).
"""

from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd

S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
NS = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}

STABLE_OR_FIAT = {"USDC", "BUSD", "TUSD", "FDUSD", "DAI", "USDP", "PAX", "USDS", "USDSB", "UST", "USTC", "SUSD",
                  "EUR", "GBP", "AUD", "TRY", "BRL", "RUB", "UAH", "NGN", "ZAR", "BIDR", "IDRT", "BVND", "AEUR",
                  "EURI", "USD1", "XUSD", "PAXG", "WBTC", "WBETH", "BFUSD", "USDE", "RLUSD"}
LEVERAGED = re.compile(r".+(UP|DOWN|BULL|BEAR)$")


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "crypto-ai/0.1"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except OSError:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)
    raise RuntimeError("unreachable")


def parse_listing(xml: bytes) -> tuple[list[str], list[str], str | None]:
    """(common prefixes, keys, next marker or None) of one S3 ListBucket page."""
    root = ET.fromstring(xml)
    prefixes = [p.text for p in root.findall("s3:CommonPrefixes/s3:Prefix", NS)]
    keys = [k.text for k in root.findall("s3:Contents/s3:Key", NS)]
    truncated = (root.findtext("s3:IsTruncated", default="false", namespaces=NS) == "true")
    nxt = root.findtext("s3:NextMarker", default=None, namespaces=NS) if truncated else None
    if truncated and not nxt:
        nxt = (keys or prefixes)[-1]
    return prefixes, keys, nxt


def list_all(prefix: str, delimiter: str | None = "/") -> tuple[list[str], list[str]]:
    prefixes, keys, marker = [], [], ""
    while True:
        q = {"prefix": prefix, **({"delimiter": delimiter} if delimiter else {}), **({"marker": marker} if marker else {})}
        url = f"{S3}?{urllib.parse.urlencode(q)}"
        p, k, marker = parse_listing(_get(url))
        prefixes += p
        keys += k
        if not marker:
            return prefixes, keys


def is_tradeable_base(symbol: str, quote: str = "USDT") -> bool:
    if not symbol.endswith(quote):
        return False
    base = symbol[: -len(quote)]
    return bool(base) and base not in STABLE_OR_FIAT and not LEVERAGED.match(base)


def symbol_months(keys: list[str]) -> list[str]:
    """'YYYY-MM' for each monthly zip in a key list."""
    out = []
    for k in keys:
        m = re.search(r"-(\d{4}-\d{2})\.zip$", k)
        if m:
            out.append(m.group(1))
    return sorted(set(out))


def spot_listing(timeframe: str = "1d", quote: str = "USDT", cache: Path = Path("data_cache/binance/listing_spot.json"),
                 refresh: bool = False, workers: int = 8) -> dict[str, list[str]]:
    """symbol -> months with data, for every USDT spot pair that ever existed (cached)."""
    if cache.exists() and not refresh:
        data = json.loads(cache.read_text())
        if data.get("timeframe") == timeframe:
            return data["symbols"]
    prefixes, _ = list_all("data/spot/monthly/klines/")
    syms = [p.rstrip("/").split("/")[-1] for p in prefixes]
    syms = [s for s in syms if s.isascii() and is_tradeable_base(s, quote)]
    from concurrent.futures import ThreadPoolExecutor

    def months(sym):
        _, keys = list_all(f"data/spot/monthly/klines/{sym}/{timeframe}/", delimiter=None)
        return sym, symbol_months(keys)

    with ThreadPoolExecutor(workers) as ex:
        out = dict(ex.map(months, syms))
    out = {s: m for s, m in out.items() if m}
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"timeframe": timeframe, "fetched": str(pd.Timestamp.now(tz="UTC")), "symbols": out}))
    return out


def futures_listing(timeframe: str = "1d", quote: str = "USDT",
                    cache: Path = Path("data_cache/binance/listing_futures.json"), refresh: bool = False,
                    workers: int = 8) -> dict[str, dict[str, list[str]]]:
    """symbol -> {"klines": months, "funding": months} for every USD-M perpetual that ever existed."""
    if cache.exists() and not refresh:
        data = json.loads(cache.read_text())
        if data.get("timeframe") == timeframe:
            return data["symbols"]
    prefixes, _ = list_all("data/futures/um/monthly/klines/")
    syms = [p.rstrip("/").split("/")[-1] for p in prefixes]
    syms = [s for s in syms if s.isascii() and is_tradeable_base(s, quote)]
    from concurrent.futures import ThreadPoolExecutor

    def months(sym):
        _, k = list_all(f"data/futures/um/monthly/klines/{sym}/{timeframe}/", delimiter=None)
        _, f = list_all(f"data/futures/um/monthly/fundingRate/{sym}/", delimiter=None)
        return sym, {"klines": symbol_months(k), "funding": symbol_months(f)}

    with ThreadPoolExecutor(workers) as ex:
        out = dict(ex.map(months, syms))
    out = {s: m for s, m in out.items() if m["klines"]}
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"timeframe": timeframe, "fetched": str(pd.Timestamp.now(tz="UTC")), "symbols": out}))
    return out
