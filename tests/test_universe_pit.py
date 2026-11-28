"""Q6: point-in-time universe, no look-ahead, delisting handling, S3 listing parsing."""

import numpy as np
import pandas as pd
import pytest

from crypto_ai.data.sources.binance_listing import is_tradeable_base, parse_listing, symbol_months
from crypto_ai.research.universe_pit import PITConfig, membership, panels, survivors_only
from crypto_ai.research.xsection import Panel, simulate_xs


def _universe(n=200):
    idx = pd.date_range("2020-01-01", periods=n, freq="1D", tz="UTC")
    rng = np.random.default_rng(0)
    def tok(start, end, vol):
        c = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.03, n))), index=idx)
        c[:start] = np.nan
        if end is not None:
            c[end:] = np.nan
        q = pd.Series(vol, index=idx).where(c.notna())
        return pd.DataFrame({"close": c, "volume": q / c, "quote_volume": q}).dropna()
    return {"OLD": tok(0, None, 5e6), "NEW": tok(120, None, 9e6), "DEAD": tok(0, 150, 8e6), "THIN": tok(0, None, 2e5)}


CFG = PITConfig(top_n=2, min_dollar_volume=1e6, volume_window=10, min_history_days=20)


def test_token_enters_only_after_listing_and_history():
    close, qv = panels(_universe())
    m = membership(close, qv, CFG)
    first_new = m.index[m["NEW"]].min()
    assert first_new >= close["NEW"].first_valid_index() + pd.Timedelta(days=20)
    assert first_new.day == 1                                     # enters on a rebalance date
    assert not m["THIN"].any()                                    # illiquid: never tradeable
    assert not m["DEAD"].iloc[150:].any()                         # gone after delisting


def test_membership_has_no_look_ahead():
    u = _universe()
    close, qv = panels(u)
    m1 = membership(close, qv, CFG)
    qv2 = qv.copy()
    qv2.iloc[100:] *= 1000                                        # change the FUTURE only
    m2 = membership(close, qv2, CFG)
    pd.testing.assert_frame_equal(m1.iloc[:101], m2.iloc[:101])


def test_no_future_fill_and_forced_exit_on_delisting():
    u = _universe()
    close, qv = panels(u)
    assert close["NEW"].iloc[:120].isna().all()                   # nothing back-filled before listing
    p = Panel(close, close * 0 + 1)
    score = pd.DataFrame(0.0, index=close.index, columns=close.columns)
    score["DEAD"] = 1.0                                           # always pick DEAD
    port = {"rebalance": 40, "top_k": 1, "inv_vol": 0, "market_ma": 0}   # rebalances at 0, 40, ..., 160
    tradable = close.notna()
    r_stale, g_stale = simulate_xs(score, p, port, 365, target_vol=10.0, tradable=tradable)
    r_pit, g_pit = simulate_xs(score, p, port, 365, target_vol=10.0, tradable=tradable, delist_haircut=0.10)
    assert g_stale.iloc[149] > 0 and g_stale.iloc[155] > 0          # old: dead token carried at a stale price
    assert g_pit.iloc[150:160].eq(0).all()                        # PIT: sold when the price stops
    loss = r_pit.iloc[150] - r_stale.iloc[150]
    assert loss == pytest.approx(-g_stale.iloc[149] * (0.10 + 0.0015), rel=1e-6)


def test_survivors_only_drops_delisted():
    u = _universe()
    listing = {"OLDUSDT": ["2020-01", "2026-11"], "DEADUSDT": ["2020-01", "2020-05"], "NEWUSDT": ["2020-04", "2026-11"],
               "THINUSDT": ["2020-01", "2026-11"]}
    assert set(survivors_only(u, listing, "2026-10")) == {"OLD", "NEW", "THIN"}


def test_listing_parsing_and_filters():
    xml = b"""<?xml version="1.0" encoding="UTF-8"?><ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">
    <IsTruncated>true</IsTruncated><NextMarker>data/x/B/</NextMarker>
    <CommonPrefixes><Prefix>data/x/A/</Prefix></CommonPrefixes>
    <Contents><Key>data/spot/monthly/klines/LUNAUSDT/1d/LUNAUSDT-1d-2022-05.zip</Key></Contents>
    <Contents><Key>data/spot/monthly/klines/LUNAUSDT/1d/LUNAUSDT-1d-2022-05.zip.CHECKSUM</Key></Contents></ListBucketResult>"""
    prefixes, keys, nxt = parse_listing(xml)
    assert prefixes == ["data/x/A/"] and nxt == "data/x/B/" and symbol_months(keys) == ["2022-05"]
    assert is_tradeable_base("LUNAUSDT") and not is_tradeable_base("BTCUPUSDT")
    assert not is_tradeable_base("USDCUSDT") and not is_tradeable_base("ETHBTC")
