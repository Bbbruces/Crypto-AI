"""Phase F1 "Flow & Positioning": mechanism tests for H1 (order-flow imbalance) and H2 (crowded
positioning / forced unwinds). Specification: research_log/fase_f1_protocol.md (registered).

Nothing here runs on import. `run_f1()` refuses to run without explicit approval AND a registered
protocol hash. The functions below are pure (DataFrame in, DataFrame out), causal, and tested for
truncation invariance in tests/test_fase_f1.py.

Panel conventions: daily UTC index (bar open time; information complete at the bar close = 00:00 of
the next day), columns = perp base symbols. Read window [2020-01-01, 2023-01-01) (warm-up allowed),
evaluation window [2020-07-01, 2023-01-01). Missing = NaN everywhere.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from . import flow_data as FD
from . import stats_e as S

ROOT = Path(__file__).resolve().parents[2]
LOG = ROOT / "research_log"
PROTOCOL = LOG / "fase_f1_protocol.md"
CONFIGS_FILE = LOG / "fase_f1_configs.json"
LEDGER = LOG / "fase_f1_run_ledger.json"
READ_START, EVAL_START, EVAL_END = FD.READ_START, FD.EVAL_START, FD.DEV_END

EXCLUDED = ("BTCDOM", "DEFI", "FOOTBALL", "BLUEBIRD", "DOTECO", "BTCST")
TS_ASSETS = ("BTC", "ETH", "SOL")
N_NULL = 999
BOOT_SEED, BOOT_REPS, BOOT_BLOCK = 20261130, 2000, 21
ROLL = 90                      # rolling window (days) for TS regressions, z-scores, percentiles
ROLL_MIN = 60                  # minimum valid observations in a rolling window
XS_MIN_N = 10                  # minimum cross-section for an XS regression / IC
XS_MIN_N_ORTH = 15             # minimum cross-section for the 5-regressor orthogonalisation
UNWIND_PCT = 0.90              # unwind day: range AND quote-volume percentile >= 0.90 (own past 90 days)
NEUTRAL_BAND = 0.30            # control days: |C - 0.5| < 0.30 (crowding not extreme)
MATCH_TOL = 0.05               # control matching tolerance on range / volume percentile
MATCH_K = 5                    # up to 5 controls per event
MATCH_MIN_GAP = 10             # control day at least 10 days from the event day
DECLUSTER = 5                  # same-asset events within 5 days: keep the first
MIN_EVENTS_H2E, MIN_ASSETS_H2 = 100, 15
POOL_MIN = 5                   # amendment F1-1: minimum conditional pool size (incl. the event day)
MAX_EXCLUDED_SHARE = 0.20      # amendment F1-1: more than 20% of events excluded -> not decidable
MIN_DAYS_H2R = 300
MIN_SIGN_CHANGES_H1TS = 100
REGIME_LOOKBACK, REGIME_THRESHOLD = 90, 0.25
PERIODS = {"2020H2": ("2020-07-01", "2021-01-01"), "2021": ("2021-01-01", "2022-01-01"),
           "2022": ("2022-01-01", "2023-01-01")}


# ======================================================================================================
# 1. Configurations (exactly 30; 4 primary)
# ======================================================================================================
@dataclass(frozen=True)
class Config:
    id: str
    trial: str          # H1-XS | H1-TS | H2-E | H2-R
    family: str         # H1 | H2 (DSR variance family)
    primary: bool
    params: dict = field(default_factory=dict)


TRIAL_NO = {"H1-XS": 11, "H1-TS": 12, "H2-E": 13, "H2-R": 14}
PLACEBO_NO = {"H1-XS": 21, "H1-TS": 22, "H2-E": 23}
SIDES = {"H1-XS": "two-sided", "H1-TS": "two-sided", "H2-E": "greater", "H2-R": "greater"}


def configs() -> list[Config]:
    out = []
    for L in (1, 3, 7):
        for h in (1, 3, 5):
            out.append(Config(f"H1-XS|L{L}|h{h}|top40", "H1-XS", "H1", L == 3 and h == 3, {"L": L, "h": h, "top_n": 40}))
    for n in (20, 60):
        out.append(Config(f"H1-XS|L3|h3|top{n}", "H1-XS", "H1", False, {"L": 3, "h": 3, "top_n": n}))
    for L in (1, 3, 7):
        for h in (1, 3, 5):
            out.append(Config(f"H1-TS|L{L}|h{h}", "H1-TS", "H1", L == 3 and h == 3, {"L": L, "h": h}))
    for q in (0.80, 0.90):
        for h in (1, 3, 5):
            out.append(Config(f"H2-E|q{q:.2f}|h{h}|top40", "H2-E", "H2", q == 0.80 and h == 3, {"q": q, "h": h, "top_n": 40}))
    for q in (0.80, 0.90):
        for h in (3, 5):
            out.append(Config(f"H2-R|q{q:.2f}|h{h}|top40", "H2-R", "H2", q == 0.80 and h == 5, {"q": q, "h": h, "top_n": 40}))
    return out


def configs_json() -> str:
    return json.dumps([asdict(c) for c in configs()], indent=1, sort_keys=True)


def check_configs() -> dict:
    cs = configs()
    ids = [c.id for c in cs]
    prim = {c.trial: c.id for c in cs if c.primary}
    assert len(cs) == 30, len(cs)
    assert len(set(ids)) == 30, "duplicate ids"
    assert sorted(prim) == sorted(TRIAL_NO) and sum(c.primary for c in cs) == 4, prim
    assert prim == {"H1-XS": "H1-XS|L3|h3|top40", "H1-TS": "H1-TS|L3|h3",
                    "H2-E": "H2-E|q0.80|h3|top40", "H2-R": "H2-R|q0.80|h5|top40"}, prim
    fam = {f: sum(c.family == f for c in cs) for f in ("H1", "H2")}
    assert fam == {"H1": 20, "H2": 10}, fam
    return {"n": 30, "primary": prim, "families": fam}


def seed_for(trial: str, run: int, placebo: bool = False) -> int:
    return 100_000 * (PLACEBO_NO[trial] if placebo else TRIAL_NO[trial]) + run


# ======================================================================================================
# 2. Panel (real data; built only inside run_f1)
# ======================================================================================================
def _spot_symbol(col: str) -> tuple[str, float]:
    for pre, k in (("1000000", 1e6), ("1000", 1e3)):
        if col.startswith(pre) and len(col) > len(pre):
            return col[len(pre):] + "USDT", k
    return col + "USDT", 1.0


def perp_symbols(cache: Path = FD.CACHE) -> list[str]:
    """Perp base symbols with >= 1 daily archive in the read window (from file NAMES; nothing opened)."""
    root = cache / "futures" / "um" / "monthly" / "klines"
    lo, hi = READ_START.tz_convert(None).to_period("M"), EVAL_END.tz_convert(None).to_period("M")
    out = []
    for d in sorted(root.glob("*USDT")):
        months = [pd.Period(f.stem.split("-1d-")[-1], "M") for f in (d / "1d").glob("*.zip")] if (d / "1d").exists() else []
        if any(lo <= m < hi for m in months):
            base = d.name[:-4]
            if base not in EXCLUDED:
                out.append(base)
    return out


def build_panel(cache: Path = FD.CACHE, symbols: list[str] | None = None) -> dict:  # pragma: no cover - real data
    from .universe_pit import PITConfig, membership
    symbols = symbols if symbols is not None else perp_symbols(cache)
    fields = {k: {} for k in ("close", "high", "low", "volume", "quote_volume", "taker_buy_quote_volume", "count",
                              "spot_close", "funding")}
    for b in symbols:
        k, _ = FD.klines(b + "USDT", "perp", "1d", READ_START, EVAL_END, cache)
        for c in ("close", "high", "low", "volume", "quote_volume", "taker_buy_quote_volume", "count"):
            fields[c][b] = k[c]
        ss, fac = _spot_symbol(b)
        sp, _ = FD.klines(ss, "spot", "1d", READ_START, EVAL_END, cache)
        fields["spot_close"][b] = sp["close"] * fac
        f, _ = FD.funding_daily(b + "USDT", READ_START, EVAL_END, cache)
        fields["funding"][b] = f["funding"]
    P = {c: pd.DataFrame(v) for c, v in fields.items()}
    check_panel(P)
    P["tradable"] = tradable(P["close"], P["volume"])
    for n in (20, 40, 60):
        m = membership(P["close"], P["quote_volume"],
                       PITConfig(top_n=n, min_dollar_volume=5e6, volume_window=30, min_history_days=60))
        P[f"members_{n}"] = m & P["tradable"]
    return P


def check_panel(P: dict) -> None:
    for k, v in P.items():
        if isinstance(v, pd.DataFrame) and len(v.index):
            if v.index.max() >= EVAL_END or v.index.min() < READ_START:
                raise FD.DevWindowError(f"panel field {k} outside the read window")
            bad = [c for c in v.columns if c in EXCLUDED]
            if bad:
                raise ValueError(f"excluded instruments in panel: {bad}")


# ======================================================================================================
# 3. Features (all causal: value at t uses data up to the close of t only)
# ======================================================================================================
def tradable(close: pd.DataFrame, volume: pd.DataFrame) -> pd.DataFrame:
    """Zombie rule: a perp day with volume == 0 (or no price) is not tradable; excluded list never."""
    t = close.notna() & (volume > 0)
    for c in EXCLUDED:
        if c in t.columns:
            t[c] = False
    return t


def all_tradable(trad: pd.DataFrame, n: int) -> pd.DataFrame:
    """True at t when the asset was tradable on every day t-n+1..t."""
    return trad.astype(float).rolling(n, min_periods=n).min().fillna(0).astype(bool)


def ofi(tbq: pd.DataFrame, qv: pd.DataFrame, trad: pd.DataFrame, L: int) -> pd.DataFrame:
    """Quote-weighted order-flow imbalance over the L days t-L+1..t:
    OFI = sum(2*taker_buy_quote - quote_volume) / sum(quote_volume), in [-1, 1].
    NaN unless all L days are tradable and the denominator > 0 (equivalent to the quote-volume-weighted
    mean of the daily OFIs)."""
    ok = all_tradable(trad, L)
    num = (2 * tbq - qv).rolling(L, min_periods=L).sum()
    den = qv.rolling(L, min_periods=L).sum()
    return (num / den).where(ok & (den > 0))


def logret(close: pd.DataFrame, trad: pd.DataFrame, k: int) -> pd.DataFrame:
    """ln(C_t / C_{t-k}); NaN unless tradable on every day t-k..t."""
    return np.log(close / close.shift(k)).where(all_tradable(trad, k + 1))


def fwd_return(close: pd.DataFrame, trad: pd.DataFrame, h: int) -> pd.DataFrame:
    """TARGET (evaluation only): ln(C_{t+h} / C_t); NaN unless tradable on t..t+h. The panel ends at
    2022-12-31, so the last h days have no target (never filled from outside the window)."""
    ok = all_tradable(trad, h + 1).shift(-h, fill_value=False)
    return np.log(close.shift(-h) / close).where(ok)


def fund7(funding: pd.DataFrame, trad: pd.DataFrame) -> pd.DataFrame:
    """Mean daily funding over t-6..t; NaN if any of the 7 days is NaN (incomplete) or t not tradable."""
    return funding.rolling(7, min_periods=7).mean().where(trad)


def _ols_resid(y: np.ndarray, X: np.ndarray) -> np.ndarray:
    """OLS residuals of y on [1, X] (equal weights). Rank-deficient X -> least-squares solution."""
    A = np.column_stack([np.ones(len(y)), X])
    beta, *_ = np.linalg.lstsq(A, y, rcond=None)
    return y - A @ beta


def xs_residual(y: pd.DataFrame, X: list[pd.DataFrame], members: pd.DataFrame, min_n: int) -> pd.DataFrame:
    """Per-day cross-sectional OLS residual of y on [1, X...] over members with all inputs finite.
    Uses only day-t values (no pooling over days). Days with fewer than min_n valid assets: all NaN."""
    Y = y.to_numpy(float)
    XX = [x.reindex_like(y).to_numpy(float) for x in X]
    M = members.reindex_like(y).fillna(False).to_numpy(bool)
    O = np.full(Y.shape, np.nan)
    for t in range(len(y)):
        ok = M[t] & np.isfinite(Y[t])
        for x in XX:
            ok &= np.isfinite(x[t])
        if ok.sum() >= min_n:
            O[t, ok] = _ols_resid(Y[t, ok], np.column_stack([x[t, ok] for x in XX]))
    return pd.DataFrame(O, index=y.index, columns=y.columns)


def ts_residual(y: pd.Series, X: list[pd.Series], window: int = ROLL, min_obs: int = ROLL_MIN) -> pd.Series:
    """Per-asset residual at t of y_t on [1, X_t] with coefficients estimated on t-window..t-1 ONLY."""
    Y = y.to_numpy(float)
    XX = np.column_stack([x.reindex(y.index).to_numpy(float) for x in X])
    out = np.full(len(Y), np.nan)
    for t in range(len(Y)):
        if not (np.isfinite(Y[t]) and np.isfinite(XX[t]).all()):
            continue
        a = max(0, t - window)
        yy, xx = Y[a:t], XX[a:t]
        ok = np.isfinite(yy) & np.isfinite(xx).all(axis=1)
        if ok.sum() < min_obs:
            continue
        A = np.column_stack([np.ones(ok.sum()), xx[ok]])
        beta, *_ = np.linalg.lstsq(A, yy[ok], rcond=None)
        out[t] = Y[t] - np.concatenate([[1.0], XX[t]]) @ beta
    return pd.Series(out, index=y.index)


def past_z(x: pd.Series, window: int = ROLL, min_obs: int = ROLL_MIN) -> pd.Series:
    """x_t / std(x_{t-window..t-1}) (past only, ddof=1)."""
    sd = x.shift(1).rolling(window, min_periods=min_obs).std(ddof=1)
    return (x / sd).where(sd > 0)


def past_pct(x: pd.DataFrame, window: int = ROLL, min_obs: int = ROLL_MIN) -> pd.DataFrame:
    """Percentile of x_t within its own past window t-window..t-1: (#{past < x_t} + 0.5 #{past == x_t}) / n."""
    X = x.to_numpy(float)
    out = np.full(X.shape, np.nan)
    for t in range(X.shape[0]):
        a = max(0, t - window)
        past = X[a:t]
        for j in range(X.shape[1]):
            v = X[t, j]
            if not np.isfinite(v):
                continue
            p = past[:, j]
            p = p[np.isfinite(p)]
            if len(p) >= min_obs:
                out[t, j] = ((p < v).sum() + 0.5 * (p == v).sum()) / len(p)
    return pd.DataFrame(out, index=x.index, columns=x.columns)


def btc_regime(btc_close: pd.Series) -> pd.Series:
    """bull / bear / sideways from ln(C_t / C_{t-90}) of BTCUSDT perp daily close (threshold 0.25);
    label known at the close of t. Built from flow_data (read window) only."""
    tr = np.log(btc_close / btc_close.shift(REGIME_LOOKBACK))
    lab = pd.Series("sideways", index=btc_close.index, dtype=object)
    lab[tr > REGIME_THRESHOLD] = "bull"
    lab[tr < -REGIME_THRESHOLD] = "bear"
    return lab.where(tr.notna())


# ---- H1 signals ----------------------------------------------------------------------------------------
def h1_xs_signal(P: dict, L: int, top_n: int) -> dict:
    """Primary: residual of OFI_L on the same-window log return r_L (per-day XS OLS, intercept, equal
    weight, N >= 10). Orthogonalised (for M3): that residual further regressed per day on
    [mom1, mom7, mom28, fund7] (N >= 15). Placebo PL2: abnormal quote volume (ln of the L-day sum over
    L x median daily quote volume of t-30..t-1), residualised on r_L like the primary."""
    trad, mem = P["tradable"], P[f"members_{top_n}"]
    o = ofi(P["taker_buy_quote_volume"], P["quote_volume"], trad, L)
    rL = logret(P["close"], trad, L)
    resid = xs_residual(o, [rL], mem, XS_MIN_N)
    ctrl = [logret(P["close"], trad, 1), logret(P["close"], trad, 7), logret(P["close"], trad, 28), fund7(P["funding"], trad)]
    orth = xs_residual(resid, ctrl, mem, XS_MIN_N_ORTH)
    av = abnormal_volume(P["quote_volume"], trad, L)
    pl2 = xs_residual(av, [rL], mem, XS_MIN_N)
    return {"signal": resid, "orth": orth, "placebo_volume": pl2, "members": mem}


def abnormal_volume(qv: pd.DataFrame, trad: pd.DataFrame, L: int) -> pd.DataFrame:
    base = qv.shift(L).rolling(30, min_periods=20).median()
    s = qv.rolling(L, min_periods=L).sum()
    return np.log(s / (L * base)).where(all_tradable(trad, L) & (base > 0) & (s > 0))


def h1_ts_signal(P: dict, L: int) -> dict:
    """Per asset in TS_ASSETS: e_t = OFI_L,t - (a + b r_L,t) with (a, b) from t-90..t-1 (>= 60 obs);
    z_t = e_t / std(e_{t-90..t-1}). Orthogonalised (M3): e_t residualised the same way on
    [r_L, mom1, mom7, mom28, fund7], then z-scored. Placebo PL2: abnormal volume, same procedure."""
    trad = P["tradable"]
    o = ofi(P["taker_buy_quote_volume"], P["quote_volume"], trad, L)
    rL = logret(P["close"], trad, L)
    m1, m7, m28 = (logret(P["close"], trad, k) for k in (1, 7, 28))
    f7 = fund7(P["funding"], trad)
    av = abnormal_volume(P["quote_volume"], trad, L)
    sig, orth, pl = {}, {}, {}
    for a in TS_ASSETS:
        if a not in o.columns:
            continue
        e = ts_residual(o[a], [rL[a]])
        sig[a] = past_z(e)
        eo = ts_residual(o[a], [rL[a], m1[a], m7[a], m28[a], f7[a]])
        orth[a] = past_z(eo)
        pl[a] = past_z(ts_residual(av[a], [rL[a]]))
    return {"signal": pd.DataFrame(sig), "orth": pd.DataFrame(orth), "placebo_volume": pd.DataFrame(pl)}


# ---- H2 crowding and unwind ----------------------------------------------------------------------------
def crowding(P: dict) -> pd.DataFrame:
    """C_t = mean of the past-90-day percentiles (>= 60 obs) of fund7_t, basis_t and OFI7_t, all three
    required. basis_t = perp close / (factor x spot close) - 1 (no spot pair -> NaN -> excluded)."""
    trad = P["tradable"]
    basis = (P["close"] / P["spot_close"] - 1).where(trad)
    parts = [past_pct(fund7(P["funding"], trad)), past_pct(basis),
             past_pct(ofi(P["taker_buy_quote_volume"], P["quote_volume"], trad, 7))]
    stack = np.stack([p.to_numpy(float) for p in parts])
    C = np.where(np.isfinite(stack).all(axis=0), stack.mean(axis=0), np.nan)
    return pd.DataFrame(C, index=P["close"].index, columns=P["close"].columns)


def unwind_parts(P: dict) -> dict:
    """Range_t = (H_t - L_t) / C_{t-1}; its past-90 percentile; quote volume past-90 percentile; daily OFI."""
    trad = P["tradable"]
    rng = ((P["high"] - P["low"]) / P["close"].shift(1)).where(trad & trad.shift(1, fill_value=False))
    return {"range_pct": past_pct(rng), "vol_pct": past_pct(P["quote_volume"].where(trad)),
            "ofi1": ofi(P["taker_buy_quote_volume"], P["quote_volume"], trad, 1)}


def h2_events(C: pd.DataFrame, U: dict, members: pd.DataFrame, q: float) -> pd.DataFrame:
    """Event on EVALUATION day t: C_{t-1} >= q (long-crowded, s=+1) or <= 1-q (short-crowded, s=-1), AND range and
    quote-volume percentiles >= 0.90 on t, AND OFI_t opposite to the crowding (s=+1: OFI_t < 0;
    s=-1: OFI_t > 0); member and tradable on t. Declustered: per asset keep the first event, drop any
    within the next 5 days. Returns rows (date, asset, s, range_pct, vol_pct)."""
    Cp = C.shift(1)
    evd = pd.Series(eval_mask(C.index), index=C.index)              # events exist on evaluation days only
    rows = []
    for a in C.columns:
        m = members[a].reindex(C.index).fillna(False).astype(bool) & evd
        rp, vp, o1 = U["range_pct"][a], U["vol_pct"][a], U["ofi1"][a]
        unwind = (rp >= UNWIND_PCT) & (vp >= UNWIND_PCT) & m
        longc = (Cp[a] >= q) & unwind & (o1 < 0)
        shortc = (Cp[a] <= 1 - q) & unwind & (o1 > 0)
        last = None
        for t in C.index[(longc | shortc).to_numpy()]:
            if last is not None and (t - last).days <= DECLUSTER:
                continue
            rows.append({"date": t, "asset": a, "s": 1 if longc[t] else -1,
                         "range_pct": float(rp[t]), "vol_pct": float(vp[t])})
            last = t
    return _ev_frame(rows)


def _ev_frame(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["date", "asset", "s", "range_pct", "vol_pct"])
    df["date"] = pd.to_datetime(df["date"], utc=True).astype("datetime64[ns, UTC]")
    df["s"] = df["s"].astype(int)
    return df


def match_controls(ev: pd.DataFrame, C: pd.DataFrame, U: dict, members: pd.DataFrame, regime: pd.Series,
                   event_dates_by_asset: dict | None = None) -> list[list[pd.Timestamp]]:
    """Controls per event, chosen ONLY from information known at the control day's close (no forward
    returns): evaluation days only; same asset, member and tradable, |C_{d-1} - 0.5| < 0.30, same BTC regime as the event's
    (label at t-1 vs d-1), |range_pct_d - range_pct_t| <= 0.05 and |vol_pct_d - vol_pct_t| <= 0.05,
    |d - t| > 10 days, d not within 5 days of a real event of that asset. Up to 5 nearest by
    sqrt(drange^2 + dvol^2), ties by date distance, then earlier date."""
    Cp, regp = C.shift(1), regime.shift(1).reindex(C.index)
    event_dates_by_asset = event_dates_by_asset or {}
    out = []
    for _, e in ev.iterrows():
        a, t = e["asset"], e["date"]
        m = members[a].reindex(C.index).fillna(False).astype(bool)
        cand = m & ((Cp[a] - 0.5).abs() < NEUTRAL_BAND) & (regp == regp.get(t)) \
            & ((U["range_pct"][a] - e["range_pct"]).abs() <= MATCH_TOL) & ((U["vol_pct"][a] - e["vol_pct"]).abs() <= MATCH_TOL)
        cand &= pd.Series(np.abs((C.index - t).days) > MATCH_MIN_GAP, index=C.index)
        cand &= pd.Series(eval_mask(C.index), index=C.index)          # controls: evaluation days only
        for d0 in event_dates_by_asset.get(a, []):
            cand &= pd.Series(np.abs((C.index - d0).days) > DECLUSTER, index=C.index)
        idx = C.index[cand.fillna(False).to_numpy()]
        if len(idx) == 0:
            out.append([])
            continue
        dist = np.sqrt((U["range_pct"][a].loc[idx] - e["range_pct"]) ** 2 + (U["vol_pct"][a].loc[idx] - e["vol_pct"]) ** 2)
        order = sorted(range(len(idx)), key=lambda i: (round(float(dist.iloc[i]), 12), abs((idx[i] - t).days), idx[i]))
        out.append([idx[i] for i in order[:MATCH_K]])
    return out


# ======================================================================================================
# 4. Statistics (evaluation window only)
# ======================================================================================================
def eval_mask(index: pd.DatetimeIndex) -> np.ndarray:
    return np.asarray((index >= EVAL_START) & (index < EVAL_END))


def daily_ic(signal: pd.DataFrame, target: pd.DataFrame, members: pd.DataFrame | None, min_n: int = XS_MIN_N) -> pd.Series:
    """Spearman IC per evaluation day over assets with finite signal and target (and member)."""
    s, y = signal.to_numpy(float), target.reindex_like(signal).to_numpy(float)
    M = np.ones(s.shape, bool) if members is None else members.reindex_like(signal).fillna(False).to_numpy(bool)
    ev = eval_mask(signal.index)
    out = np.full(len(signal), np.nan)
    for t in np.where(ev)[0]:
        ok = M[t] & np.isfinite(s[t]) & np.isfinite(y[t])
        if ok.sum() >= min_n:
            out[t] = _spearman(s[t, ok], y[t, ok])
    return pd.Series(out, index=signal.index).iloc[np.where(ev)[0]]


def _rank(x: np.ndarray) -> np.ndarray:
    return pd.Series(x).rank(method="average").to_numpy()


def _spearman(a: np.ndarray, b: np.ndarray) -> float:
    ra, rb = _rank(a), _rank(b)
    ra, rb = ra - ra.mean(), rb - rb.mean()
    d = math.sqrt(float(ra @ ra) * float(rb @ rb))
    return float(ra @ rb / d) if d > 0 else float("nan")


def nw_lags(h: int) -> int:
    return max(10, h)


def ic_stat(ic: pd.Series, h: int) -> dict:
    x = ic.dropna()
    return {"mean_ic": float(x.mean()) if len(x) else float("nan"), "t_nw": S.newey_west_t(x, nw_lags(h)),
            "n_days": int(len(x))}


def xs_perm_null(signal: pd.DataFrame, target: pd.DataFrame, members: pd.DataFrame, h: int, trial: str,
                 runs: int = N_NULL, placebo: bool = False, min_n: int = XS_MIN_N) -> np.ndarray:
    """Null t-statistics: per run, signal values permuted within each evaluation day among the assets
    entering that day's IC; seed = 100000 x trial + run (numpy default_rng)."""
    s, y = signal.to_numpy(float), target.reindex_like(signal).to_numpy(float)
    M = members.reindex_like(signal).fillna(False).to_numpy(bool)
    days = []
    for t in np.where(eval_mask(signal.index))[0]:
        ok = M[t] & np.isfinite(s[t]) & np.isfinite(y[t])
        if ok.sum() >= min_n:
            ra, rb = _rank(s[t, ok]), _rank(y[t, ok])
            days.append((ra - ra.mean(), rb - rb.mean()))
    out = np.empty(runs)
    for r in range(runs):
        rng = np.random.default_rng(seed_for(trial, r, placebo))
        ics = []
        for ra, rb in days:
            p = ra[rng.permutation(len(ra))]
            d = math.sqrt(float(p @ p) * float(rb @ rb))
            ics.append(float(p @ rb / d) if d > 0 else np.nan)
        out[r] = S.newey_west_t(pd.Series(ics).dropna(), nw_lags(h))
    return out


def ts_panel_stat(z: pd.DataFrame, fwd: pd.DataFrame, sigma: pd.DataFrame, h: int) -> dict:
    """x_{a,t} = z_{a,t} * fwd_{a,t,h} / (sigma_{a,t} sqrt(h)); m_t = mean over available assets;
    statistic = mean(m_t) over evaluation days, Newey-West t with lags max(10, h)."""
    y = fwd.reindex_like(z) / (sigma.reindex_like(z) * math.sqrt(h))
    x = (z * y).iloc[np.where(eval_mask(z.index))[0]]
    m = x.mean(axis=1, skipna=True).where(x.notna().any(axis=1))
    mm = m.dropna()
    per_asset = {a: float(x[a].mean()) for a in x.columns}
    return {"mean": float(mm.mean()) if len(mm) else float("nan"), "t_nw": S.newey_west_t(mm, nw_lags(h)),
            "n_days": int(len(mm)), "per_asset_mean": per_asset}


def realized_sigma(close: pd.DataFrame, trad: pd.DataFrame) -> pd.DataFrame:
    """Std of daily log returns over t-89..t (known at the close of t), >= 60 obs."""
    return logret(close, trad, 1).rolling(ROLL, min_periods=ROLL_MIN).std(ddof=1)


def shift_range(T: int) -> range:
    """Amendment F1-1: ALL admissible common shifts k in {21, ..., T-21} (exhaustive, no seeds)."""
    return range(BOOT_BLOCK, T - BOOT_BLOCK + 1)


def common_shift(frame: pd.DataFrame, k: int) -> pd.DataFrame:
    """Circularly shift the EVALUATION-day rows of every column by the SAME k (values move together
    with their NaNs, so cross-asset dependence and each series' missingness pattern move intact);
    warm-up rows are never moved into, or out of, the evaluation window."""
    ev = eval_mask(frame.index)
    arr = frame.to_numpy(float).copy()
    arr[ev] = np.roll(arr[ev], k, axis=0)
    return pd.DataFrame(arr, index=frame.index, columns=frame.columns)


def ts_shift_null(z: pd.DataFrame, fwd: pd.DataFrame, sigma: pd.DataFrame, h: int) -> dict:
    """Amendment F1-1 (H1-TS, primary and placebo PL2): exhaustive common-shift null. For every
    k in shift_range(T) the signal of ALL assets is shifted by the same k over the evaluation days;
    targets and their validity masks stay in place. Returns {"k": [...], "null": array, "K": K}."""
    T = int(eval_mask(z.index).sum())
    ks = list(shift_range(T))
    null = np.array([ts_panel_stat(common_shift(z, k), fwd, sigma, h)["t_nw"] for k in ks])
    return {"k": ks, "null": null, "K": len(ks)}


def p_value(obs: float, null: np.ndarray, side: str) -> float:
    """(1 + #(null >= obs)) / (1 + n); two-sided on absolute values. With an exhaustive null
    (amendment F1-1) n = K and the minimum attainable p is 1 / (1 + K)."""
    null = np.asarray(null, float)
    null = null[np.isfinite(null)]
    if side == "two-sided":
        return float((1 + np.sum(np.abs(null) >= abs(obs))) / (1 + len(null)))
    return float((1 + np.sum(null >= obs)) / (1 + len(null)))


def sign_changes(z: pd.DataFrame) -> int:
    zz = z.iloc[np.where(eval_mask(z.index))[0]]
    return int(sum(((np.sign(zz[a].dropna()).diff().abs() > 0)).sum() for a in zz.columns))


def h2e_stat(ev: pd.DataFrame, controls: list, fwd: pd.DataFrame) -> dict:
    """T = mean over events with >= 1 control of [s fwd_t - mean_c s fwd_c] (fwd = h-day log return)."""
    vals, dates = [], []
    for (_, e), cs in zip(ev.iterrows(), controls):
        y = fwd.at[e["date"], e["asset"]] if e["date"] in fwd.index else np.nan
        yc = [fwd.at[d, e["asset"]] for d in cs]
        yc = [v for v in yc if np.isfinite(v)]
        if np.isfinite(y) and yc:
            vals.append(e["s"] * y - e["s"] * float(np.mean(yc)))
            dates.append(e["date"])
    return {"T": float(np.mean(vals)) if vals else float("nan"), "n_events": len(vals),
            "values": vals, "dates": dates}


def h2r_stat(C: pd.DataFrame, U: dict, members: pd.DataFrame, fwd: pd.DataFrame, sigma: pd.DataFrame,
             q: float, h: int) -> dict:
    """D = mean_E[min(zf, 0)^2] - mean_N[min(zf, 0)^2], zf = fwd_h / (sigma sqrt(h)); E = member days
    with C_{t-1} >= q that are NOT unwind days; N = member days with |C_{t-1} - 0.5| < 0.30."""
    Cp = C.shift(1)
    unw = (U["range_pct"] >= UNWIND_PCT) & (U["vol_pct"] >= UNWIND_PCT)
    zf = fwd / (sigma * math.sqrt(h))
    dn = np.minimum(zf, 0) ** 2
    ev = pd.DataFrame(False, index=C.index, columns=C.columns)
    ev.iloc[np.where(eval_mask(C.index))[0]] = True
    m = members.reindex_like(C).fillna(False).astype(bool) & ev & dn.notna()
    E = m & (Cp >= q) & ~unw.fillna(False)
    N = m & ((Cp - 0.5).abs() < NEUTRAL_BAND)
    e_vals, n_vals = dn[E].stack().dropna(), dn[N].stack().dropna()
    return {"D": float(e_vals.mean() - n_vals.mean()) if len(e_vals) and len(n_vals) else float("nan"),
            "n_E": int(E.to_numpy().sum()), "n_N": int(N.to_numpy().sum()),
            "assets_E": int(E.any().sum()), "E": E, "N": N, "dn": dn}


def date_block_bootstrap(values: list[float], dates: list, block: int = BOOT_BLOCK, reps: int = BOOT_REPS,
                         seed: int = BOOT_SEED, level: float = 0.90) -> tuple[float, float]:
    """Moving-block bootstrap over CALENDAR evaluation days: blocks of 21 consecutive days are drawn
    with replacement until the window length is covered; all observations dated inside a drawn block
    enter the resample (cross-asset dependence on the same day is kept together)."""
    days = pd.date_range(EVAL_START, EVAL_END - pd.Timedelta("1D"), freq="D", tz="UTC")
    pos = {d: i for i, d in enumerate(days)}
    by_day: dict[int, list[float]] = {}
    for v, d in zip(values, dates):
        if pd.Timestamp(d) not in pos:
            raise ValueError(f"observation dated {d} is outside the evaluation window")
        by_day.setdefault(pos[pd.Timestamp(d)], []).append(v)
    n = len(days)
    rng = np.random.default_rng(seed)
    stats = []
    for _ in range(reps):
        starts = rng.integers(0, n - block + 1, size=math.ceil(n / block))
        sample = [v for s0 in starts for i in range(s0, s0 + block) for v in by_day.get(i, [])]
        stats.append(float(np.mean(sample)) if sample else np.nan)
    a = (1 - level) / 2
    return float(np.nanquantile(stats, a)), float(np.nanquantile(stats, 1 - a))


def period_signs(values: list[float], dates: list) -> dict:
    s = pd.Series(values, index=pd.DatetimeIndex(dates))
    if len(s) and (s.index.min() < EVAL_START or s.index.max() >= EVAL_END):
        raise ValueError("period statistics only over the evaluation window")
    return {k: float(s[(s.index >= pd.Timestamp(a, tz="UTC")) & (s.index < pd.Timestamp(b, tz="UTC"))].mean())
            for k, (a, b) in PERIODS.items()}


def coverage(frames: dict[str, pd.DataFrame], members: pd.DataFrame) -> dict:
    """Share of evaluation member-days with NaN per input column (criterion D2: <= 5% per year)."""
    out = {}
    m = members.copy()
    m.iloc[~eval_mask(m.index)] = False
    for k, f in frames.items():
        for y, (a, b) in PERIODS.items():
            sel = (m.index >= pd.Timestamp(a, tz="UTC")) & (m.index < pd.Timestamp(b, tz="UTC"))
            mm = m[sel]
            tot = int(mm.to_numpy().sum())
            nan = int((mm & f.reindex_like(m)[sel].isna()).to_numpy().sum())
            out[f"{k}|{y}"] = {"member_days": tot, "nan": nan, "share": nan / tot if tot else float("nan")}
    return out


# ======================================================================================================
# 5. Registration and the guarded runner
# ======================================================================================================
def protocol_hash() -> str:
    return hashlib.sha256(PROTOCOL.read_bytes()).hexdigest()


def configs_hash() -> str:
    return hashlib.sha256(CONFIGS_FILE.read_bytes()).hexdigest()


AMENDMENT = LOG / "fase_f1_amendment_1.md"


def code_hash() -> str:
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def _registered() -> bool:
    """Original protocol + configs registered, AND amendment F1-1 registered with the CURRENT code hash."""
    from . import registry
    ph, ch = protocol_hash(), configs_hash()
    ah = hashlib.sha256(AMENDMENT.read_bytes()).hexdigest() if AMENDMENT.exists() else None
    ents = registry.entries()
    base = any(e["run"] == "fase-f1-protocol-20261129" and ph in e.get("note", "") and ch in e.get("note", "") for e in ents)
    amd = ah is not None and any(e["run"] == "fase-f1-amendement-1-20261129" and ah in e.get("note", "")
                                 and code_hash() in e.get("note", "") for e in ents)
    return base and amd


def run_f1(approved: bool = False) -> dict:  # pragma: no cover - only after the user's explicit approval
    """The F1 run. Refuses unless approved=True, the protocol and config hashes are registered, the
    config list equals the code, and the run ledger is empty (one run only)."""
    if not approved:
        raise PermissionError("F1 run requires the user's explicit approval (approved=True)")
    if not _registered() or CONFIGS_FILE.read_text() != configs_json():
        raise PermissionError("protocol/configs not registered or changed since registration")
    if LEDGER.exists():
        raise PermissionError(f"F1 already run: {LEDGER.read_text()}")
    LEDGER.write_text(json.dumps({"started": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
                                  "protocol_sha256": protocol_hash(), "configs_sha256": configs_hash(),
                                  "amendment_1_sha256": hashlib.sha256(AMENDMENT.read_bytes()).hexdigest(),
                                  "code_sha256": code_hash()}))
    P = build_panel()
    return evaluate_all(P)


def _ts_inputs(P: dict, h: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    cols = [a for a in TS_ASSETS if a in P["close"].columns]
    trad = P["tradable"][cols]
    return fwd_return(P["close"][cols], trad, h), realized_sigma(P["close"][cols], trad)


def evaluate_config(P: dict, c: Config, regime: pd.Series, C: pd.DataFrame | None, U: dict | None) -> dict:
    """All statistics of one configuration (no nulls). Same code for primary and robustness cells."""
    pr = c.params
    if c.trial == "H1-XS":
        sg = h1_xs_signal(P, pr["L"], pr["top_n"])
        fwd = fwd_return(P["close"], P["tradable"], pr["h"])
        ic = daily_ic(sg["signal"], fwd, sg["members"])
        both = sg["orth"].notna() & sg["signal"].notna()
        ic_c = daily_ic(sg["signal"].where(both), fwd, sg["members"], XS_MIN_N_ORTH)
        ic_o = daily_ic(sg["orth"].where(both), fwd, sg["members"], XS_MIN_N_ORTH)
        ic_pl = daily_ic(sg["placebo_volume"], fwd, sg["members"])
        st = ic_stat(ic, pr["h"])
        return {"stat": st, "t_obs": st["t_nw"], "m3_common": ic_stat(ic_c, pr["h"]), "m3_orth": ic_stat(ic_o, pr["h"]),
                "placebo_volume": ic_stat(ic_pl, pr["h"]), "periods": period_signs(list(ic.dropna()), list(ic.dropna().index)),
                "_signal": sg, "_fwd": fwd}
    if c.trial == "H1-TS":
        sg = h1_ts_signal(P, pr["L"])
        fwd, sig = _ts_inputs(P, pr["h"])
        st = ts_panel_stat(sg["signal"], fwd, sig, pr["h"])
        both = sg["signal"].notna() & sg["orth"].notna()
        stc = ts_panel_stat(sg["signal"].where(both), fwd, sig, pr["h"])
        sto = ts_panel_stat(sg["orth"].where(both), fwd, sig, pr["h"])
        stp = ts_panel_stat(sg["placebo_volume"], fwd, sig, pr["h"])
        y = (sg["signal"] * fwd.reindex_like(sg["signal"]) / (sig.reindex_like(sg["signal"]) * math.sqrt(pr["h"])))
        m = y.iloc[np.where(eval_mask(y.index))[0]].mean(axis=1).dropna()
        return {"stat": st, "t_obs": st["t_nw"], "m3_common": stc, "m3_orth": sto, "placebo_volume": stp,
                "sign_changes": sign_changes(sg["signal"]), "periods": period_signs(list(m), list(m.index)),
                "_signal": sg, "_fwd": fwd, "_sigma": sig}
    mem = P[f"members_{pr['top_n']}"]
    fwd = fwd_return(P["close"], P["tradable"], pr["h"])
    if c.trial == "H2-E":
        ev = h2_events(C, U, mem, pr["q"])
        by_asset = {a: list(g["date"]) for a, g in ev.groupby("asset")} if len(ev) else {}
        el, info, elig = h2e_eligibility(ev, C, U, mem, regime)         # amendment F1-1: same set for T and null
        ctl = match_controls(el, C, U, mem, regime, by_asset)
        st = h2e_stat(el, ctl, fwd)
        ci = date_block_bootstrap(st["values"], st["dates"]) if st["values"] else (float("nan"), float("nan"))
        with_ctl = np.array([bool(x) for x in ctl], bool)
        assets = int(el.loc[with_ctl, "asset"].nunique()) if len(el) else 0
        elig.update({"with_controls": int(with_ctl.sum()), "without_controls": int((~with_ctl).sum())})
        pl = _h2_placebo_events(C, U, mem)
        return {"stat": {k: v for k, v in st.items() if k not in ("values", "dates")}, "t_obs": st["T"], "ci90": ci,
                "n_events_raw": int(len(ev)), "assets_with_controls": assets, "eligibility": elig,
                "events_without_controls": int((~with_ctl).sum()),
                "periods": period_signs(st["values"], st["dates"]) if st["values"] else {},
                "_events": ev, "_eligible": el, "_info": info, "_controls": ctl, "_by_asset": by_asset,
                "_placebo_events": pl, "_fwd": fwd}
    sig = realized_sigma(P["close"], P["tradable"])
    st = h2r_stat(C, U, mem, fwd, sig, pr["q"], pr["h"])
    vals, dates = _h2r_daily_diff(st)
    ci = date_block_bootstrap(vals, dates) if vals else (float("nan"), float("nan"))
    return {"stat": {k: v for k, v in st.items() if k in ("D", "n_E", "n_N", "assets_E")}, "t_obs": st["D"], "ci90": ci,
            "periods": period_signs(vals, dates) if vals else {}, "_fwd": fwd, "_sigma": sig}


def _h2_placebo_events(C, U, members) -> pd.DataFrame:
    Cp = C.shift(1)
    rows = []
    for a in C.columns:
        m = members[a].reindex(C.index).fillna(False).astype(bool)
        unwind = (U["range_pct"][a] >= UNWIND_PCT) & (U["vol_pct"][a] >= UNWIND_PCT) & m & ((Cp[a] - 0.5).abs() < NEUTRAL_BAND)
        unwind &= U["ofi1"][a].notna() & (U["ofi1"][a] != 0)
        last = None
        for t in C.index[(unwind & pd.Series(eval_mask(C.index), index=C.index)).to_numpy()]:
            if last is not None and (t - last).days <= DECLUSTER:
                continue
            rows.append({"date": t, "asset": a, "s": -int(np.sign(U["ofi1"].at[t, a])),
                         "range_pct": float(U["range_pct"].at[t, a]), "vol_pct": float(U["vol_pct"].at[t, a])})
            last = t
    return _ev_frame(rows)


def _h2r_daily_diff(st: dict) -> tuple[list[float], list]:
    """Per evaluation day: mean downside^2 over E minus the overall N mean (for the date-block CI of D)."""
    nmean = float(st["dn"][st["N"]].stack().dropna().mean())
    e = st["dn"][st["E"]]
    vals, dates = [], []
    for t, row in e.iterrows():
        v = row.dropna()
        for x in v:
            vals.append(float(x) - nmean)
            dates.append(t)
    return vals, dates


def _h2e_base_masks(C, U, members) -> dict:
    """Per (asset, s): evaluation day, member & tradable, range and volume percentile >= 0.90, OFI_1 with
    the event's sign (s=+1: OFI<0; s=-1: OFI>0) and a finite C_{t-1}. Day-t information only."""
    Cp = C.shift(1)
    evd = pd.Series(eval_mask(C.index), index=C.index)
    out = {}
    for a in C.columns:
        base = members[a].reindex(C.index).fillna(False).astype(bool) & evd \
            & (U["range_pct"][a] >= UNWIND_PCT) & (U["vol_pct"][a] >= UNWIND_PCT) & Cp[a].notna()
        out[(a, 1)] = (base & (U["ofi1"][a] < 0)).fillna(False)
        out[(a, -1)] = (base & (U["ofi1"][a] > 0)).fillna(False)
    return out


def h2e_eligibility(ev: pd.DataFrame, C, U, members, regime) -> tuple[pd.DataFrame, list[dict], dict]:
    """Amendment F1-1 conditional pools with the registered fall-back:
    level 1 = base mask AND same BTC regime (label t-1); if < 5 days: level 2 = base mask only;
    if still < 5 days: the event is EXCLUDED from both the observed T and the null.
    Events are sorted by (asset, date); pools are sorted by date. Returns (eligible events, per-event
    info {level, key, pool}, report)."""
    ev = ev.sort_values(["asset", "date"]).reset_index(drop=True)
    regp = regime.shift(1).reindex(C.index)
    base = _h2e_base_masks(C, U, members)
    keep, info = [], []
    levels = {1: 0, 2: 0, "excluded": 0}
    for _, e in ev.iterrows():
        a, sgn, t = e["asset"], int(e["s"]), e["date"]
        m = base[(a, sgn)]
        g = regp.get(t)
        p1 = C.index[(m & (regp == g)).to_numpy()] if isinstance(g, str) else C.index[:0]
        if len(p1) >= POOL_MIN:
            keep.append(True)
            info.append({"level": 1, "key": (a, sgn, g), "pool": p1})
            levels[1] += 1
            continue
        p2 = C.index[m.to_numpy()]
        if len(p2) >= POOL_MIN:
            keep.append(True)
            info.append({"level": 2, "key": (a, sgn, None), "pool": p2})
            levels[2] += 1
            continue
        keep.append(False)
        levels["excluded"] += 1
    el = ev[np.array(keep, bool)].reset_index(drop=True) if len(ev) else ev
    n = len(ev)
    sizes = {lv: [len(x["pool"]) for x in info if x["level"] == lv] for lv in (1, 2)}
    share = {}
    for x in info:
        share.setdefault(x["key"], [len(x["pool"]), 0])[1] += 1
    ratios = [ps / ne for ps, ne in share.values()]
    rep_ = {"n_events": n, "level1": levels[1], "level2": levels[2], "excluded": levels["excluded"],
            "excluded_share": levels["excluded"] / n if n else 1.0, "n_eligible": len(el),
            "assets_eligible": int(el["asset"].nunique()) if len(el) else 0,
            "pool_size": {lv: ({"min": int(min(v)), "median": float(np.median(v)), "max": int(max(v))} if v else None)
                          for lv, v in sizes.items()},
            "pool_per_event_ratio": ({"min": float(min(ratios)), "median": float(np.median(ratios))} if ratios else None),
            "n_pools": len(share)}
    return el, info, rep_


def h2e_conditional_null(el: pd.DataFrame, info: list[dict], C, U, members, regime, fwd, real_by_asset: dict,
                         runs: int = N_NULL, trial: str = "H2-E") -> np.ndarray:
    """Amendment F1-1 null for H2-E: each ELIGIBLE event is replaced by a day from its own conditional
    pool (real event days included). Events sharing a pool get distinct days via one
    rng.permutation of the pool per run (without replacement); only when a pool has fewer days than
    events sharing it are the remaining events drawn with replacement. Pools in sorted key order,
    events in (asset, date) order; seed = 100000 x 13 + run. Sign s kept; controls by the registered
    rule; T recomputed exactly as for the observed events."""
    groups: dict = {}
    for i, x in enumerate(info):
        groups.setdefault(x["key"], (x["pool"], []))[1].append(i)
    keys = sorted(groups, key=lambda k: (k[0], k[1], "" if k[2] is None else str(k[2])))
    out = np.empty(runs)
    for r in range(runs):
        pe = pseudo_events(el, groups, keys, U, np.random.default_rng(seed_for(trial, r)))
        out[r] = h2e_stat(pe, match_controls(pe, C, U, members, regime, real_by_asset), fwd)["T"]
    return out


def pseudo_events(el: pd.DataFrame, groups: dict, keys: list, U: dict, rng: np.random.Generator) -> pd.DataFrame:
    assign = {}
    for k in keys:
        pool, idxs = groups[k]
        perm = rng.permutation(len(pool))
        for j, i in enumerate(idxs):
            assign[i] = pool[perm[j]] if j < len(pool) else pool[int(rng.integers(0, len(pool)))]
    rows = []
    for i in range(len(el)):
        a, d = el.at[i, "asset"], assign[i]
        rows.append({"date": d, "asset": a, "s": int(el.at[i, "s"]),
                     "range_pct": float(U["range_pct"].at[d, a]), "vol_pct": float(U["vol_pct"].at[d, a])})
    return _ev_frame(rows)


def h2e_placebo_matched(pl: pd.DataFrame, C, U, members, regime, fwd, real_by_asset: dict,
                        runs: int = N_NULL) -> dict:
    """DESCRIPTIVE ONLY (amendment F1-1, option A; no admission role). Placebo events (unwind days
    without crowding) versus a matched null: per placebo event a pool of evaluation days of the same
    asset, member & tradable, same BTC regime (t-1), |range_pct - range_pct_e| <= 0.05 and
    |vol_pct - vol_pct_e| <= 0.05 (no crowding or OFI condition). Events whose pool has < 5 days are
    excluded from the placebo T and its null alike. One day drawn per event and run (seed =
    100000 x 23 + run)."""
    pl = pl.sort_values(["asset", "date"]).reset_index(drop=True) if len(pl) else pl
    regp = regime.shift(1).reindex(C.index)
    evd = pd.Series(eval_mask(C.index), index=C.index)
    pools, keep = [], []
    for _, e in pl.iterrows():
        a = e["asset"]
        m = members[a].reindex(C.index).fillna(False).astype(bool) & evd & (regp == regp.get(e["date"])) \
            & ((U["range_pct"][a] - e["range_pct"]).abs() <= MATCH_TOL) & ((U["vol_pct"][a] - e["vol_pct"]).abs() <= MATCH_TOL)
        pool = C.index[m.fillna(False).to_numpy()]
        keep.append(len(pool) >= POOL_MIN)
        if keep[-1]:
            pools.append(pool)
    el = pl[np.array(keep, bool)].reset_index(drop=True) if len(pl) else pl
    obs = h2e_stat(el, match_controls(el, C, U, members, regime, real_by_asset), fwd)
    null = np.empty(runs)
    for r in range(runs):
        rng = np.random.default_rng(seed_for("H2-E", r, placebo=True))
        rows = []
        for i in range(len(el)):
            a, d = el.at[i, "asset"], pools[i][int(rng.integers(0, len(pools[i])))]
            rows.append({"date": d, "asset": a, "s": int(el.at[i, "s"]),
                         "range_pct": float(U["range_pct"].at[d, a]), "vol_pct": float(U["vol_pct"].at[d, a])})
        pe = _ev_frame(rows)
        null[r] = h2e_stat(pe, match_controls(pe, C, U, members, regime, real_by_asset), fwd)["T"]
    return {"T": obs["T"], "n_events": obs["n_events"], "n_placebo_events": int(len(pl)), "n_eligible": int(len(el)),
            "p_descriptive": p_value(obs["T"], null, "greater"), "null": null}


def h2r_shift_null(C, U, members, fwd, sigma, q, h) -> dict:
    """Amendment F1-1 (H2-R): exhaustive common-shift null. For every k in shift_range(T) the crowding
    values C of ALL assets on evaluation-day rows are shifted by the same k; warm-up rows are never
    moved. As in the observed statistic, the first evaluation day uses C_{t-1} of the last warm-up day
    (a feature value, allowed by W-a), which is not part of the shifted data.
    Returns {"k": [...], "null": array, "K": K}."""
    T = int(eval_mask(C.index).sum())
    ks = list(shift_range(T))
    null = np.array([h2r_stat(common_shift(C, k), U, members, fwd, sigma, q, h)["D"] for k in ks])
    return {"k": ks, "null": null, "K": len(ks)}


def evaluate_all(P: dict) -> dict:  # pragma: no cover - the F1 run (approval required via run_f1)
    check_panel(P)
    regime = btc_regime(P["close"]["BTC"])
    C, U = crowding(P), unwind_parts(P)
    out = {"configs": {}, "primary": {}, "coverage": {}}
    prim_p = {}
    for c in configs():
        r = evaluate_config(P, c, regime, C, U)
        out["configs"][c.id] = {k: v for k, v in r.items() if not k.startswith("_")}
        if not c.primary:
            continue
        pr, side = c.params, SIDES[c.trial]
        extra = {}
        if c.trial == "H1-XS":                                         # unchanged: seeded within-day permutation
            null = xs_perm_null(r["_signal"]["signal"], r["_fwd"], r["_signal"]["members"], pr["h"], c.trial)
            pl_null = xs_perm_null(r["_signal"]["placebo_volume"], r["_fwd"], r["_signal"]["members"], pr["h"], c.trial, placebo=True)
            pl_p = p_value(r["placebo_volume"]["t_nw"], pl_null, "two-sided")
            extra["null_method"] = "within-day permutation, 999 seeded runs"
        elif c.trial == "H1-TS":                                       # amendment F1-1: exhaustive common shift
            n = ts_shift_null(r["_signal"]["signal"], r["_fwd"], r["_sigma"], pr["h"])
            npl = ts_shift_null(r["_signal"]["placebo_volume"], r["_fwd"], r["_sigma"], pr["h"])
            null, pl_null = n["null"], npl["null"]
            pl_p = p_value(r["placebo_volume"]["t_nw"], pl_null, "two-sided")
            extra.update({"null_method": "exhaustive common shift (no seeds)", "K": n["K"], "k": n["k"],
                          "min_attainable_p": 1 / (1 + n["K"])})
        elif c.trial == "H2-E":                                        # amendment F1-1: conditional null
            mem = P[f"members_{pr['top_n']}"]
            null = h2e_conditional_null(r["_eligible"], r["_info"], C, U, mem, regime, r["_fwd"], r["_by_asset"])
            plc = h2e_placebo_matched(r["_placebo_events"], C, U, mem, regime, r["_fwd"], r["_by_asset"])
            pl_null, pl_p = None, None                                 # option A: placebo descriptive only
            extra.update({"null_method": "conditional pseudo-events, 999 seeded runs",
                          "placebo_descriptive": {k: (v if k != "null" else [float(x) for x in v]) for k, v in plc.items()}})
        else:                                                          # amendment F1-1: exhaustive common shift
            mem = P[f"members_{pr['top_n']}"]
            n = h2r_shift_null(C, U, mem, r["_fwd"], r["_sigma"], pr["q"], pr["h"])
            null, pl_null, pl_p = n["null"], None, None
            extra.update({"null_method": "exhaustive common shift (no seeds)", "K": n["K"], "k": n["k"],
                          "min_attainable_p": 1 / (1 + n["K"])})
        p = p_value(r["t_obs"], null, side)
        prim_p[c.trial] = p
        out["primary"][c.trial] = {"config": c.id, "p": p, "side": side, "placebo_p": pl_p,
                                   "null_quantiles": {q_: float(np.nanquantile(null, q_)) for q_ in (0.025, 0.05, 0.5, 0.95, 0.975)},
                                   "null": [float(x) for x in null],
                                   "placebo_null": None if pl_null is None else [float(x) for x in pl_null], **extra}
    hol = S.holm(prim_p)
    trad = P["tradable"]
    ts_mem = trad[[a for a in TS_ASSETS if a in trad.columns]]
    cov = {"H1-XS": coverage({"ofi_inputs": P["taker_buy_quote_volume"].where(trad)}, P["members_40"]),
           "H1-TS": coverage({"ofi_inputs": P["taker_buy_quote_volume"][ts_mem.columns].where(ts_mem)}, ts_mem),
           "H2": coverage({"ofi_inputs": P["taker_buy_quote_volume"].where(trad), "funding": P["funding"].where(trad),
                           "spot": P["spot_close"].where(trad)}, P["members_40"])}
    out["coverage"] = cov
    for tr, v in out["primary"].items():
        v["p_holm"] = hol[tr]["p_holm"]
        v["criteria"] = criteria(tr, out["configs"][v["config"]], v, cov["H2" if tr.startswith("H2") else tr])
        v["decision"] = ("not decidable" if v["criteria"].get("power") is False
                         else "pass to F2" if all(x for x in v["criteria"].values()) else "rejected")
    return out


def criteria(trial: str, r: dict, prim: dict, cov: dict | None = None) -> dict:
    """M1-M6 and the power gates as registered (fase_f1_protocol.md section 7, amended by
    fase_f1_amendment_1.md: H2-E without M2; H2-E power after the conditional-pool exclusion).
    M5 (D2): every NaN share in `cov` <= 5% per year (when coverage is supplied)."""
    c = {"M1_holm": prim["p_holm"] < 0.05}
    if cov is not None:
        c["M5_coverage"] = all(np.isfinite(v["share"]) and v["share"] <= 0.05 for v in cov.values())
    if trial in ("H1-XS", "H1-TS"):
        key = "mean_ic" if trial == "H1-XS" else "mean"
        c["M2_placebo"] = prim["placebo_p"] is not None and prim["placebo_p"] > 0.20
        a, b = r["m3_common"][key], r["m3_orth"][key]
        c["M3_orth"] = bool(np.isfinite(a) and np.isfinite(b) and abs(b) >= 0.5 * abs(a) and np.sign(a) == np.sign(b))
        sgn = np.sign(r["stat"][key])
        per = r["periods"]
        c["M6_periods"] = sum(np.sign(per[k]) == sgn for k in per if np.isfinite(per[k])) >= 2 and np.sign(per.get("2022", np.nan)) == sgn
        if trial == "H1-TS":
            c["power"] = r["sign_changes"] >= MIN_SIGN_CHANGES_H1TS
    elif trial == "H2-E":                                              # amendment F1-1: no M2 (placebo descriptive)
        c["M4_ci"] = np.isfinite(r["ci90"][0]) and r["ci90"][0] > 0
        per = r["periods"]
        c["M6_periods"] = sum(per.get(k, np.nan) > 0 for k in PERIODS) >= 2 and per.get("2022", np.nan) > 0
        el = r["eligibility"]
        c["power"] = (el["n_eligible"] >= MIN_EVENTS_H2E and el["assets_eligible"] >= MIN_ASSETS_H2
                      and el["excluded_share"] <= MAX_EXCLUDED_SHARE
                      and r["stat"]["n_events"] >= MIN_EVENTS_H2E and r["assets_with_controls"] >= MIN_ASSETS_H2)
    else:
        c["M4_ci"] = np.isfinite(r["ci90"][0]) and r["ci90"][0] > 0
        per = r["periods"]
        c["M6_periods"] = sum(per.get(k, np.nan) > 0 for k in PERIODS) >= 2 and per.get("2022", np.nan) > 0
        c["power"] = r["stat"]["n_E"] >= MIN_DAYS_H2R and r["stat"]["assets_E"] >= MIN_ASSETS_H2
    return c
