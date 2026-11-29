"""Binance Public Data (data.binance.vision): free bulk history for spot and USDⓈ-M
futures (klines and funding rates), with SHA-256 checksums.

Files are monthly zips (daily zips for the current month). Raw zips are cached and
verified; parsed frames are returned in the common format. Research only — this
platform does not trade on Binance.
"""

from __future__ import annotations

import hashlib
import http.client
from concurrent.futures import ThreadPoolExecutor
import io
import logging
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

from .base import SourceInfo, register_source

log = logging.getLogger(__name__)
BASE = "https://data.binance.vision/data"
KLINE_COLS = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume",
              "trades", "taker_buy_base", "taker_buy_quote", "ignore"]
MARKET_PATH = {"spot": "spot", "futures": "futures/um"}


def utc(x) -> pd.Timestamp:
    t = pd.Timestamp(x)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def _to_utc(ts: pd.Series) -> pd.DatetimeIndex:
    """Binance switched spot timestamps from milliseconds to microseconds in 2025."""
    ts = pd.to_numeric(ts).astype("int64")
    # decide per value: files before 2025 are in ms, newer ones in us (mixed after concat)
    us = ts.where(ts > 10**14, ts * 1000)
    return pd.DatetimeIndex(pd.to_datetime(us, unit="us", utc=True))


class BinanceVision:
    info = SourceInfo("binance", "cex_spot", True, "data.binance.vision bulk files; spot + USDⓈ-M futures")

    def __init__(self, market: str = "spot", cache_dir: str | Path = "data_cache/binance", pause: float = 0.2):
        if market not in MARKET_PATH:
            raise ValueError(f"market must be one of {sorted(MARKET_PATH)}")
        self.market = market
        self.info = SourceInfo(f"binance_{market}", "cex_spot" if market == "spot" else "cex_perp", True,
                               self.info.notes)
        self.cache = Path(cache_dir)
        self.pause = pause

    # ---- download with checksum verification --------------------------------------------
    def _get(self, url: str) -> bytes | None:
        for attempt in range(4):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "crypto-ai/0.1"}),
                                            timeout=60) as r:
                    return r.read()
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    return None
                if attempt == 3:
                    raise
            except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException):
                if attempt == 3:
                    raise
            time.sleep(2 ** attempt)
        return None

    def fetch_file(self, rel: str) -> bytes | None:
        path = self.cache / rel
        if path.exists():
            return path.read_bytes()
        data = self._get(f"{BASE}/{rel}")
        time.sleep(self.pause)
        if data is None:
            return None
        checksum = self._get(f"{BASE}/{rel}.CHECKSUM")
        if checksum:
            expected = checksum.decode().split()[0]
            actual = hashlib.sha256(data).hexdigest()
            if expected != actual:
                raise IOError(f"checksum mismatch for {rel}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return data

    @staticmethod
    def _read_zip(data: bytes, names: list[str]) -> pd.DataFrame:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            raw = z.read(z.namelist()[0]).decode()
        first = raw.split("\n", 1)[0]
        header = 0 if any(c.isalpha() for c in first.split(",")[0]) else None
        df = pd.read_csv(io.StringIO(raw), header=header)
        if header is None or df.shape[1] == len(names):
            # headerless files, or files whose own header uses other names (e.g. "count" for trades):
            # the column ORDER is the documented Binance layout, so name them by position
            df.columns = names[: df.shape[1]]
        return df

    def _months(self, start: pd.Timestamp, end: pd.Timestamp) -> list[pd.Period]:
        return list(pd.period_range(start.tz_convert(None).to_period("M"), end.tz_convert(None).to_period("M"), freq="M"))

    def prefetch(self, rels: list[str], workers: int = 8) -> None:
        """Download many files concurrently into the cache (checksums verified)."""
        todo = [r for r in rels if not (self.cache / r).exists()]
        if todo:
            with ThreadPoolExecutor(workers) as ex:
                list(ex.map(self.fetch_file, todo))

    # ---- public API ---------------------------------------------------------------------------
    def ohlcv(self, symbol: str, timeframe: str, start, end) -> pd.DataFrame:
        start, end = utc(start), utc(end)
        root = MARKET_PATH[self.market]
        frames = []
        this_month = pd.Timestamp.now(tz="UTC").tz_convert(None).to_period("M")
        self.prefetch([f"{root}/monthly/klines/{symbol}/{timeframe}/{symbol}-{timeframe}-{m}.zip"
                       for m in self._months(start, end) if m < this_month])
        for m in self._months(start, end):
            data = None
            if m < this_month:
                data = self.fetch_file(f"{root}/monthly/klines/{symbol}/{timeframe}/{symbol}-{timeframe}-{m}.zip")
                if data is not None:
                    frames.append(self._read_zip(data, KLINE_COLS))
            # current month, or a just-finished month whose monthly file is not published yet: daily files
            if data is None and m >= this_month - 1:
                for d in pd.date_range(m.start_time, min(m.end_time, pd.Timestamp.now().normalize()), freq="D"):
                    data = self.fetch_file(f"{root}/daily/klines/{symbol}/{timeframe}/{symbol}-{timeframe}-{d:%Y-%m-%d}.zip")
                    if data is not None:
                        frames.append(self._read_zip(data, KLINE_COLS))
        if not frames:
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume", "quote_volume", "trades"])
        df = pd.concat(frames, ignore_index=True)
        df.index = _to_utc(df["open_time"])
        df = df[["open", "high", "low", "close", "volume", "quote_volume", "trades"]].astype(float)
        df = df[~df.index.duplicated(keep="last")].sort_index()
        return df[(df.index >= start) & (df.index <= end)]

    def funding(self, symbol: str, start, end) -> pd.DataFrame:
        if self.market != "futures":
            raise ValueError("funding rates exist only for futures")
        start, end = utc(start), utc(end)
        frames = []
        this_month = pd.Timestamp.now(tz="UTC").tz_convert(None).to_period("M")
        self.prefetch([f"futures/um/monthly/fundingRate/{symbol}/{symbol}-fundingRate-{m}.zip"
                       for m in self._months(start, end) if m < this_month])
        for m in self._months(start, end):
            if m >= this_month:
                continue  # funding is published monthly only
            data = self.fetch_file(f"futures/um/monthly/fundingRate/{symbol}/{symbol}-fundingRate-{m}.zip")
            if data is not None:
                frames.append(self._read_zip(data, ["calc_time", "funding_interval_hours", "last_funding_rate"]))
        if not frames:
            return pd.DataFrame(columns=["funding_rate", "interval_hours"])
        df = pd.concat(frames, ignore_index=True)
        df.index = _to_utc(df["calc_time"])
        out = pd.DataFrame({"funding_rate": df["last_funding_rate"].astype(float),
                            "interval_hours": df.get("funding_interval_hours", 8)}, index=df.index)
        out = out[~out.index.duplicated(keep="last")].sort_index()
        return out[(out.index >= start) & (out.index <= end)]


@register_source("binance_spot")
def _spot(**kw):
    return BinanceVision("spot", **kw)


@register_source("binance_futures")
def _futures(**kw):
    return BinanceVision("futures", **kw)
