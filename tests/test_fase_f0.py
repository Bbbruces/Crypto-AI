"""Phase F0: data integrity. Window guards, NaN (never 0) for missing data, offline loading, funding
attribution, and exact P&L identities in the research simulators. No signals, no returns studies."""

import io
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from crypto_ai.research import flow_data as FD
from crypto_ai.research.carry_e import CarryConfig, carry_e
from crypto_ai.research.costs import CostModel
from crypto_ai.research.xs_ls import LSConfig, simulate_ls

ROOT = Path(__file__).resolve().parents[1]


# ---- helpers: a fake cache ---------------------------------------------------------------------------
def _zip(text: str) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("x.csv", text)
    return b.getvalue()


def _kline_rows(days: pd.DatetimeIndex, header: bool) -> str:
    rows = ["open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume,taker_buy_quote_volume,ignore"] if header else []
    for d in days:
        ot = int(d.timestamp() * 1000)
        rows.append(f"{ot},100,110,90,105,10,{ot + 86_400_000 - 1},1000,50,6,600,0")
    return "\n".join(rows) + "\n"


def _put(cache: Path, rel: str, data: bytes):
    p = cache / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)


def _fake_kline_cache(tmp: Path, months: list[str], header_months=()):
    for m in months:
        days = pd.date_range(f"{m}-01", periods=pd.Period(m).days_in_month, freq="D", tz="UTC")
        _put(tmp, f"futures/um/monthly/klines/AAAUSDT/1d/AAAUSDT-1d-{m}.zip", _zip(_kline_rows(days, m in header_months)))


# ---- window guards -----------------------------------------------------------------------------------
def test_window_is_hard():
    FD.check_window("2020-07-01", "2023-01-01")
    FD.check_window("2020-01-01", "2023-01-01")                      # read window incl. warm-up (W-a)
    for a, b in (("2019-12-31", "2021-01-01"), ("2021-01-01", "2023-01-02"), ("2023-01-01", "2023-02-01"),
                 ("2024-07-01", "2024-08-01"), ("2022-01-01", "2021-01-01")):
        with pytest.raises(FD.DevWindowError):
            FD.check_window(a, b)
    with pytest.raises(FD.DevWindowError):
        FD.klines("BTCUSDT", "perp", "1d", "2022-06-01", "2023-02-01")
    with pytest.raises(FD.DevWindowError):
        FD.funding_daily("BTCUSDT", "2022-06-01", "2024-07-02")


def test_validation_and_holdout_archives_are_never_opened(tmp_path, monkeypatch):
    _fake_kline_cache(tmp_path, ["2022-11", "2022-12", "2023-01", "2024-07"])
    for m in ("2022-12", "2023-01"):
        _put(tmp_path, f"futures/um/monthly/fundingRate/AAAUSDT/AAAUSDT-fundingRate-{m}.zip",
             _zip("calc_time,funding_interval_hours,last_funding_rate\n"))
    opened = []
    real = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda self: opened.append(self.name) or real(self))
    FD.klines("AAAUSDT", "perp", "1d", "2022-11-01", "2023-01-01", cache=tmp_path)
    FD.funding_daily("AAAUSDT", "2022-12-01", "2023-01-01", cache=tmp_path)
    assert opened and not any(("2023-" in n) or ("2024-" in n) for n in opened)
    with pytest.raises(FD.DevWindowError):
        FD._read_month(tmp_path / "x.zip", "2023-01")
    with pytest.raises(FD.DevWindowError):
        FD._read_month(tmp_path / "x.zip", "2019-12")


def test_module_has_no_network_code_and_real_cache_loads_offline(monkeypatch):
    src = (ROOT / "crypto_ai" / "research" / "flow_data.py").read_text()
    assert "urllib" not in src and "requests" not in src and "http" not in src.replace("https://", "")
    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network")))
    if not (FD.CACHE / "futures/um/monthly/klines/BTCUSDT/1d").exists():
        pytest.skip("local cache not available")
    df, audit = FD.klines("BTCUSDT", "perp", "1d", "2022-12-01", "2023-01-01")
    assert df.index.max() < FD.DEV_END and len(df) == 31 and not audit["months_missing"]
    assert {"taker_buy_volume", "taker_buy_quote_volume", "count"} <= set(df.columns)


# ---- NaN, never zero ---------------------------------------------------------------------------------
def test_missing_month_is_nan_and_headers_parse_by_position(tmp_path):
    _fake_kline_cache(tmp_path, ["2021-01", "2021-03"], header_months=("2021-03",))
    df, audit = FD.klines("AAAUSDT", "perp", "1d", "2021-01-01", "2021-04-01", cache=tmp_path)
    assert audit["months_missing"] == ["2021-02"] and len(df) == 90
    feb = df.loc["2021-02"]
    assert feb.isna().all().all()                                    # never 0
    assert (df.loc["2021-03", "taker_buy_volume"] == 6).all() and (df.loc["2021-01", "count"] == 50).all()
    assert audit["bad_close_time"] == 0 and audit["off_grid"] == 0 and audit["duplicates"] == 0
    chk = FD.kline_checks(df)
    assert chk["bars_missing"] == 28 and chk["taker_gt_volume"] == 0 and chk["taker_share_median"] == pytest.approx(0.6)


def test_kline_checks_flag_inconsistencies():
    idx = pd.date_range("2021-01-01", periods=4, freq="D", tz="UTC")
    df = pd.DataFrame({"open": 1.0, "high": [2, 2, 0.5, 2], "low": 0.5, "close": 1.0, "volume": [10, 10, 10, 0],
                       "quote_volume": 10.0, "count": [5, 5, 5, 0], "taker_buy_volume": [5, 11, 5, 0],
                       "taker_buy_quote_volume": [5, 5, 12, 0], "close_time": 0}, index=idx)
    c = FD.kline_checks(df)
    assert c["taker_gt_volume"] == 1 and c["taker_quote_gt_quote"] == 1 and c["ohlc_inconsistent"] == 1
    assert c["zero_volume_bars"] == 1 and c["zero_count_bars"] == 1


def test_funding_attribution_completeness_and_window_end(tmp_path):
    ev = []
    for d in pd.date_range("2022-12-01", "2022-12-31", freq="D", tz="UTC"):
        for h in (8, 16, 24):
            t = d + pd.Timedelta(hours=h)
            if t < FD.DEV_END and not (d.day == 10 and h == 16):          # one event missing on 10 Dec
                ev.append(f"{int(t.timestamp() * 1000)},8,0.0001")
    _put(tmp_path, "futures/um/monthly/fundingRate/AAAUSDT/AAAUSDT-fundingRate-2022-12.zip",
         _zip("calc_time,funding_interval_hours,last_funding_rate\n" + "\n".join(ev) + "\n"))
    f, audit = FD.funding_daily("AAAUSDT", "2022-11-01", "2023-01-01", cache=tmp_path)
    assert audit["months_missing"] == ["2022-11"] and f.loc["2022-11"]["funding"].isna().all()   # missing month: NaN
    assert f.loc["2022-12-05", "funding"] == pytest.approx(0.0003)                              # 3 events, 24h
    assert np.isnan(f.loc["2022-12-10", "funding"]) and f.loc["2022-12-10", "hours_covered"] == 16
    # the 00:00 event of 2023-01-01 (settles 31 Dec 16-24h) lives in the Jan-2023 archive -> not read -> NaN
    assert np.isnan(f.loc["2022-12-31", "funding"]) and f.loc["2022-12-31", "n_events"] == 2
    # an event at exactly 00:00 belongs to the PREVIOUS day
    assert f.loc["2022-12-01", "n_events"] == 3


def test_aggregation_check_detects_mismatch():
    days = pd.date_range("2021-01-01", periods=2, freq="D", tz="UTC")
    q = pd.date_range("2021-01-01", periods=192, freq="15min", tz="UTC")
    intr = pd.DataFrame({"close": 1.0, "volume": 1.0, "quote_volume": 1.0, "count": 1.0, "taker_buy_volume": 0.5,
                         "taker_buy_quote_volume": 0.5}, index=q)
    daily = pd.DataFrame({"volume": [96.0, 100.0], "quote_volume": 96.0, "count": 96.0, "taker_buy_volume": 48.0,
                          "taker_buy_quote_volume": 48.0}, index=days)
    a = FD.aggregation_check(daily, intr)
    assert a["days_compared"] == 2 and a["max_rel_diff_volume"] == pytest.approx(0.04) and a["max_rel_diff_count"] == 0


# ---- existing loader: missing funding opt-in NaN ------------------------------------------------------
def test_load_perps_daily_missing_funding_modes(monkeypatch):
    from crypto_ai.data.sources import binance_vision as BV
    from crypto_ai.research.phase_d_sources import load_perps_daily
    days = pd.date_range("2021-01-01", periods=4, freq="D", tz="UTC")
    ohlcv = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1.0, "quote_volume": 1.0,
                          "trades": 1.0}, index=days)
    ev = pd.DatetimeIndex([days[0] + pd.Timedelta(hours=h) for h in (8, 16, 24)] + [days[1] + pd.Timedelta(hours=8)])
    fund = pd.DataFrame({"funding_rate": 0.001, "interval_hours": 8}, index=ev)
    monkeypatch.setattr(BV.BinanceVision, "ohlcv", lambda self, *a, **k: ohlcv)
    monkeypatch.setattr(BV.BinanceVision, "funding", lambda self, *a, **k: fund)
    listing = {"AAAUSDT": {"klines": ["2021-01"]}}
    legacy = load_perps_daily(listing, end="2021-02-01")["AAA"]["funding"]
    strict = load_perps_daily(listing, end="2021-02-01", missing_funding="nan")["AAA"]["funding"]
    assert legacy.tolist() == pytest.approx([0.003, 0.001, 0.0, 0.0])           # legacy: silent zeros (phase D/E)
    assert strict.iloc[0] == pytest.approx(0.003) and strict.iloc[1:].isna().all()   # partial / empty days: NaN
    with pytest.raises(ValueError):
        load_perps_daily(listing, end="2021-02-01", missing_funding="ffill")


# ---- P&L identity: carry_e -----------------------------------------------------------------------------
IDX = pd.date_range("2021-01-04", periods=120, freq="D", tz="UTC")


def _carry(n, path, high, f=0.004, spot=None):
    idx = IDX[:n]
    p = pd.DataFrame({"A": path}, index=idx)
    h = pd.DataFrame({"A": high}, index=idx)
    sp = pd.DataFrame({"A": spot if spot is not None else path}, index=idx)
    fund = pd.DataFrame({"A": f}, index=idx)
    one = pd.DataFrame(True, index=idx, columns=["A"])
    big = pd.DataFrame(1e10, index=idx, columns=["A"])
    sig = pd.DataFrame(0.03, index=idx, columns=["A"])
    return p, h, sp, fund, one, big, big, sig


def _assert_identity(r):
    parts = r[["funding", "basis", "costs", "liquidation", "unhedged", "delist"]].sum(axis=1)
    assert np.allclose(r["pnl"], parts, atol=1e-12, rtol=0)
    eq = (1 + r["ret"]).cumprod()
    assert np.allclose(eq.diff().fillna(eq.iloc[0] - 1), r["pnl"], atol=1e-12, rtol=0)
    assert r["pnl"].sum() == pytest.approx(eq.iloc[-1] - 1, abs=1e-12)


def test_carry_pnl_identity_with_liquidation_and_unhedged_day():
    n = 60
    path = np.full(n, 100.0)
    high = path.copy()
    high[30] = 160.0
    path[31] = 80.0
    r, eps = carry_e(*_carry(n, path, high), start=IDX[0], cfg=CarryConfig(leverage=2.0, max_positions=1), costs=CostModel())
    assert eps[0]["reason"] == "liquidated" and r["liquidation"].iloc[30] < 0 and r["unhedged"].iloc[31] < 0
    _assert_identity(r)
    # the old 'gross' (funding + basis) misses exactly the liquidation and unhedged parts
    assert (r["funding"] + r["basis"] + r["costs"]).sum() - r["pnl"].sum() == pytest.approx(
        -(r["liquidation"] + r["unhedged"] + r["delist"]).sum(), abs=1e-12)


def test_carry_pnl_identity_with_buffer_cuts_gaps_and_delisting():
    n = 100
    path = np.concatenate([np.full(20, 100.0), np.linspace(100, 148, 60), np.full(20, 148.0)])
    args = list(_carry(n, path, path.copy(), f=0.0012))
    r, _ = carry_e(*args, start=IDX[0], cfg=CarryConfig(leverage=2.0, max_positions=1, buffer=(3, 6)), costs=CostModel())
    assert r["topups"].sum() >= 1
    _assert_identity(r)
    args = list(_carry(n, np.full(n, 100.0), np.full(n, 100.0), f=0.003))
    args[0] = args[0].copy()
    args[0].iloc[40:] = np.nan                                         # perp disappears -> delisted after 3 days
    r, eps = carry_e(*args, start=IDX[0], cfg=CarryConfig(max_positions=1), costs=CostModel())
    assert any(e["reason"] == "delisted" for e in eps) and r["delist"].sum() < 0
    _assert_identity(r)


def test_carry_missing_funding_raise_mode():
    n = 40
    args = list(_carry(n, np.full(n, 100.0), np.full(n, 100.0), f=0.003))
    args[3] = args[3].copy()
    args[3].iloc[20] = np.nan                                          # funding missing on a held day
    r, _ = carry_e(*args, start=IDX[0], cfg=CarryConfig(max_positions=1), costs=CostModel())   # legacy: booked as 0
    assert r["funding"].iloc[20] == 0.0
    with pytest.raises(ValueError, match="missing funding"):
        carry_e(*args, start=IDX[0], cfg=CarryConfig(max_positions=1, missing_funding="raise"), costs=CostModel())


# ---- P&L identity: simulate_ls -------------------------------------------------------------------------
def _ls_inputs(n=200, k=6, seed=3):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2021-01-01", periods=n, freq="D", tz="UTC")
    cols = [f"A{i}" for i in range(k)]
    close = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(0, 0.03, (n, k)), axis=0)), index=idx, columns=cols)
    tgt = pd.DataFrame(np.tile([0.5, 0.5, 0, 0, -0.5, -0.5], (n, 1)), index=idx, columns=cols)
    tgt.iloc[::14] = tgt.iloc[::14] * -1                                # some turnover
    adv = pd.DataFrame(1e9, index=idx, columns=cols)
    sig = pd.DataFrame(0.03, index=idx, columns=cols)
    fund = pd.DataFrame(rng.normal(1e-4, 1e-4, (n, k)), index=idx, columns=cols)
    return tgt, close, adv, sig, fund


def test_simulate_ls_additive_identity_and_strict_equity_identity():
    tgt, close, adv, sig, fund = _ls_inputs()
    for strict in (False, True):
        res = simulate_ls(tgt, close, adv, sig, funding=fund, cfg=LSConfig(target_vol=None, rebalance_every=1,
                                                                             pnl_identity=strict), start=close.index[0])
        parts = res[["gross_ret", "funding", "delist_loss", "costs"]].sum(axis=1)
        assert np.allclose(res["ret"], parts, atol=1e-15, rtol=0)        # additive identity (both modes)
        path = (1 + res["ret"]).cumprod()
        gap = float(np.abs(path - res["equity"]).max())
        if strict:
            assert gap < 1e-12                                            # compounding identity: exact
        else:
            assert gap > 1e-9                                             # legacy: cost booked on post-move equity
    legacy = simulate_ls(tgt, close, adv, sig, funding=fund, cfg=LSConfig(target_vol=None, rebalance_every=1),
                         start=close.index[0])
    strict = simulate_ls(tgt, close, adv, sig, funding=fund, cfg=LSConfig(target_vol=None, rebalance_every=1,
                                                                            pnl_identity=True), start=close.index[0])
    total = legacy["gross_ret"] + legacy["funding"] + legacy["delist_loss"]
    assert np.allclose(strict["costs"], legacy["costs"] * (1 + total), atol=1e-15)   # same trades, other booking
    assert np.allclose(strict["equity"], legacy["equity"])


def test_simulate_ls_missing_funding_raise_mode():
    tgt, close, adv, sig, fund = _ls_inputs()
    fund = fund.copy()
    fund.iloc[50, 0] = np.nan
    simulate_ls(tgt, close, adv, sig, funding=fund, cfg=LSConfig(), start=close.index[0])       # legacy: as 0
    with pytest.raises(ValueError, match="missing funding"):
        simulate_ls(tgt, close, adv, sig, funding=fund, cfg=LSConfig(missing_funding="raise"), start=close.index[0])


# ---- regime helper bound -------------------------------------------------------------------------------
def test_regimes_daily_passes_end(monkeypatch):
    import crypto_ai.research.universe_binance as UB
    from crypto_ai.research.fase_d_study import regimes_daily
    seen = {}
    idx = pd.date_range("2020-01-01", "2022-12-31 20:00", freq="4h", tz="UTC")

    def fake(symbols, end=None, **k):
        seen["end"] = end
        return {"BTC": pd.DataFrame({"close": np.linspace(1, 2, len(idx))}, index=idx)}, {}
    monkeypatch.setattr(UB, "load_binance_universe", fake)
    reg = regimes_daily(end=FD.DEV_END)
    assert seen["end"] == FD.DEV_END and reg.index.max() < FD.DEV_END
