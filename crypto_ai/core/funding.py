"""Historical funding as a per-bar schedule (signed: positive = longs pay shorts).

Built from funding events (e.g. Binance USDⓈ-M, every 8h, or 2h under stress). The rate
applied to the bar ending at t is the sum of all funding events in (previous bar, t].
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


class FundingSchedule:
    def __init__(self, events: dict[str, pd.Series]):
        self.events = {a: s.sort_index() for a, s in events.items()}
        self._cum = {a: s.cumsum() for a, s in self.events.items()}

    @classmethod
    def from_binance_csv(cls, mapping: dict[str, str | Path]) -> "FundingSchedule":
        """mapping: asset -> path of a `binance_futures_<SYM>_funding.csv` written by `crypto-ai data`."""
        ev = {}
        for asset, path in mapping.items():
            df = pd.read_csv(path, index_col=0)
            df.index = pd.to_datetime(df.index, utc=True, format="mixed")
            ev[asset] = df["funding_rate"].astype(float)
        return cls(ev)

    def rate(self, asset: str, prev_ts, ts) -> float | None:
        """Total funding rate for the interval (prev_ts, ts]; None when no data covers it."""
        cum = self._cum.get(asset)
        if cum is None or len(cum) == 0:
            return None
        ts, prev_ts = pd.Timestamp(ts), pd.Timestamp(prev_ts)
        if ts < cum.index[0] or prev_ts > cum.index[-1]:
            return None
        hi = cum.iloc[cum.index.searchsorted(ts, side="right") - 1] if ts >= cum.index[0] else 0.0
        lo_pos = cum.index.searchsorted(prev_ts, side="right") - 1
        lo = cum.iloc[lo_pos] if lo_pos >= 0 else 0.0
        return float(hi - lo)

    def per_bar(self, asset: str, index: pd.DatetimeIndex) -> pd.Series:
        out = np.full(len(index), np.nan)
        for i in range(1, len(index)):
            r = self.rate(asset, index[i - 1], index[i])
            if r is not None:
                out[i] = r
        return pd.Series(out, index=index)
