"""Offline Hyperliquid fakes for SM1.2/SM1.3 tests. Payload shapes follow the 9 Dec 2026 probe."""

from __future__ import annotations

import json

from crypto_ai.smart_money.config import SmartMoneyConfig
from crypto_ai.smart_money.hyperliquid.client import InfoClient, WeightLimiter
from crypto_ai.smart_money.store import SmartMoneyStore

DAY = 86_400_000
HOUR = 3_600_000
NOW = 1_796_774_400_000  # 9 Dec 2026 00:00 UTC

A1 = "0x" + "a1" * 20
A2 = "0x" + "a2" * 20
MM = "0x" + "ee" * 20


class Clock:
    def __init__(self, ms=NOW):
        self.ms = ms

    def __call__(self):
        return self.ms


def make_fill(tid, t, coin="BTC", side="B", sz="0.1"):
    return {"closedPnl": "0.0", "coin": coin, "crossed": True, "dir": "Open Long", "fee": "0.01",
            "feeToken": "USDC", "hash": f"0x{tid:064x}", "oid": 1000 + tid, "px": "97000.0", "side": side,
            "startPosition": "0.0", "sz": sz, "tid": tid, "time": t, "twapId": None}


def lb_row(addr, account_value, pnl_all, pnl_month="0", vlm_all="0", name=None):
    def perf(pnl, vlm):
        return {"pnl": str(pnl), "roi": "0.1", "vlm": str(vlm)}
    return {"ethAddress": addr, "accountValue": str(account_value), "displayName": name, "prize": 0,
            "windowPerformances": [["day", perf(0, 0)], ["week", perf(0, 0)], ["month", perf(pnl_month, 0)],
                                   ["allTime", perf(pnl_all, vlm_all)]]}


def make_portfolio(start_ms, now=NOW, n=80, pnl_per_day=100.0, vlm="123456.7"):
    """allTime/perpAllTime histories from ``start_ms`` to ``now`` with linear cumulative pnl."""
    step = (now - start_ms) / (n - 1)
    ts = [int(start_ms + i * step) for i in range(n)]
    av = [[t, str(10_000 + (t - start_ms) / DAY * pnl_per_day)] for t in ts]
    pnl = [[t, str((t - start_ms) / DAY * pnl_per_day)] for t in ts]
    hist = {"accountValueHistory": av, "pnlHistory": pnl, "vlm": vlm}
    short = {"accountValueHistory": av[-2:], "pnlHistory": pnl[-2:], "vlm": vlm}
    return [["day", short], ["week", short], ["month", short], ["allTime", hist],
            ["perpDay", short], ["perpWeek", short], ["perpMonth", short], ["perpAllTime", hist]]


def make_state(positions: dict, t=NOW, account_value="10000.0"):
    aps = []
    for coin, szi in positions.items():
        aps.append({"type": "oneWay", "position": {
            "coin": coin, "szi": szi, "entryPx": "100.0", "positionValue": "1000.0", "unrealizedPnl": "5.0",
            "returnOnEquity": "0.01", "liquidationPx": None, "marginUsed": "100.0", "maxLeverage": 40,
            "leverage": {"type": "cross", "value": 10},
            "cumFunding": {"allTime": "1.0", "sinceOpen": "0.5", "sinceChange": "0.1"}}})
    summary = {"accountValue": account_value, "totalNtlPos": "1000.0", "totalRawUsd": "9000.0",
               "totalMarginUsed": "100.0"}
    return {"assetPositions": aps, "marginSummary": summary, "crossMarginSummary": summary,
            "crossMaintenanceMarginUsed": "50.0", "withdrawable": "9900.0", "time": t}


def make_meta():
    universe = [{"name": "BTC", "szDecimals": 5, "maxLeverage": 40},
                {"name": "ETH", "szDecimals": 4, "maxLeverage": 25},
                {"name": "OLD", "szDecimals": 0, "maxLeverage": 3, "isDelisted": True}]
    ctxs = [{"dayNtlVlm": "1000000.0", "dayBaseVlm": "10.0", "funding": "0.0000125", "impactPxs": ["96990.0", "97010.0"],
             "markPx": "97000.0", "midPx": "97000.5", "openInterest": "500.0", "oraclePx": "96995.0",
             "premium": "0.0001", "prevDayPx": "96000.0"},
            {"dayNtlVlm": "500000.0", "dayBaseVlm": "100.0", "funding": "0.00001", "impactPxs": None,
             "markPx": "3500.0", "midPx": None, "openInterest": "1000.0", "oraclePx": "3499.0",
             "premium": None, "prevDayPx": "3400.0"},
            {"dayNtlVlm": "0.0", "dayBaseVlm": "0.0", "funding": "0.0", "impactPxs": None, "markPx": "1.0",
             "midPx": None, "openInterest": "0.0", "oraclePx": "1.0", "premium": None, "prevDayPx": "1.0"}]
    return [{"universe": universe, "marginTables": []}, ctxs]


def make_candles(coin, start, end, step=HOUR):
    """Candles opening in [start, end]; the last one may still be open at ``end``."""
    out, t = [], start - start % step
    while t <= end:
        out.append({"t": t, "T": t + step - 1, "s": coin, "i": "1h", "o": "1", "c": "2", "h": "3", "l": "0.5",
                    "v": "10", "n": 5})
        t += step
    return out


class FakeHL:
    """Serves leaderboard GET and info POSTs from in-memory data, like the real API (oldest-first,
    inclusive startTime, capped pages). ``fail[(type, user_or_coin)] = status`` injects errors."""

    def __init__(self, clock: Clock):
        self.clock = clock
        self.leaderboard = {"leaderboardRows": []}
        self.portfolio: dict = {}
        self.fills: dict = {}
        self.states: dict = {}
        self.ledger: dict = {}
        self.funding: dict = {}
        self.funding_hist: dict = {}
        self.candles: dict = {}
        self.meta = make_meta()
        self.pages = {"userFillsByTime": 2000, "userNonFundingLedgerUpdates": 2000, "userFunding": 500,
                      "fundingHistory": 500, "candleSnapshot": 5000}
        self.fail: dict = {}
        self.calls: list = []

    def _range(self, items, body, page):
        out = [x for x in sorted(items, key=lambda x: x["time"]) if x["time"] >= body["startTime"]
               and ("endTime" not in body or x["time"] <= body["endTime"])]
        return out[:page]

    def __call__(self, url, data, timeout):
        if data is None:
            self.calls.append({"type": "leaderboard"})
            return 200, json.dumps(self.leaderboard).encode()
        body = json.loads(data)
        self.calls.append(body)
        t = body["type"]
        who = body.get("user") or body.get("coin") or (body.get("req") or {}).get("coin")
        if (t, who) in self.fail:
            return self.fail[(t, who)], b"Failed to deserialize the JSON body"
        if t == "portfolio":
            return 200, json.dumps(self.portfolio.get(who, [])).encode()
        if t == "clearinghouseState":
            return 200, json.dumps(self.states.get(who, make_state({}, self.clock()))).encode()
        if t == "userFillsByTime":
            return 200, json.dumps(self._range(self.fills.get(who, []), body, self.pages[t])).encode()
        if t == "userNonFundingLedgerUpdates":
            return 200, json.dumps(self._range(self.ledger.get(who, []), body, self.pages[t])).encode()
        if t == "userFunding":
            return 200, json.dumps(self._range(self.funding.get(who, []), body, self.pages[t])).encode()
        if t == "fundingHistory":
            return 200, json.dumps(self._range(self.funding_hist.get(who, []), body, self.pages[t])).encode()
        if t == "candleSnapshot":
            r = body["req"]
            out = [k for k in self.candles.get(r["coin"], []) if r["startTime"] <= k["t"] <= r["endTime"]]
            return 200, json.dumps(out[: self.pages[t]]).encode()
        if t == "metaAndAssetCtxs":
            return 200, json.dumps(self.meta).encode()
        if t == "perpDexs":
            return 200, json.dumps([None, {"name": "xyz", "fullName": "XYZ", "deployer": "0x0"}]).encode()
        return 422, b"unknown type"


def setup(tmp_path, **cfg_overrides):
    """(cfg, store, client, fake, clock) wired together, fully offline."""
    cfg = SmartMoneyConfig()
    for section, values in cfg_overrides.items():
        for k, v in values.items():
            if isinstance(getattr(getattr(cfg, section), k), dict):
                getattr(getattr(cfg, section), k).update(v)
            else:
                setattr(getattr(cfg, section), k, v)
    store = SmartMoneyStore(tmp_path / "sm.sqlite")
    clock = Clock()
    fake = FakeHL(clock)
    fake.pages.update(cfg.api.page_size)
    client = InfoClient("https://x/info", store, limiter=WeightLimiter(10**9), transport=fake,
                        sleep=lambda s: None, now_ms=clock, max_retries=0)
    return cfg, store, client, fake, clock
