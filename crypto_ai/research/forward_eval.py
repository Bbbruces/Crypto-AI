"""Pre-registered forward evaluation of "BIN ensemble gediversifieerd (10)".

Protocol: research_log/forward_protocol_ensemble_div10.md (v1, registered 2026-11-30) as amended by
research_log/forward_protocol_ensemble_div10_amendment_1.md (C1-C4 of the independent audit).
Effective criteria: research_log/forward_protocol_ensemble_div10_v2.json (== criteria_dict()).

Not part of the league code manifest (league.CODE_FILES), so the frozen candidate's code hash is
unaffected. Nothing here downloads data. `forward_extract` replays the frozen engine exactly like
`league.engine_run` (parity-tested) and additionally snapshots the venue trade counter and the risk
manager's hard-stop state; it is only called at an evaluation date, never by the tests on real data.

Primary hypothesis H_FW: the net Sharpe of the candidate over the forward period is > 0, tested as a
one-sided Newey-West (HAC) z-test on DAILY net returns, group-sequential with two efficacy looks and a
Lan-DeMets O'Brien-Fleming-type alpha-spending function at NOMINAL one-sided alpha 0.035 (amendment C1),
chosen so that the finite-sample type-I error stays <= 0.05 in all audited scenarios.
"""

from __future__ import annotations

import math

import numpy as np

CANDIDATE = "BIN ensemble gediversifieerd (10)"
BENCHMARK = "BIN alle 70 gelijk (spot)"
CODE_HASH = "c5aa5a7ec3d21fc3343c5ab687f863dd3ab8d9879c49f7f60f7e8f4515d99ac3"
SPEC_HASH = "8e02e51a00ac6205bb6c61e64c4c513712fb651b7607aa2193b74f4ce34bc420"
START = "2026-11-28 20:00:00+00:00"          # forward = bars with open time strictly after START
FIRST_DAY = "2026-11-29"                      # first UTC day of forward data (first forward bar opens 00:00)
SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")   # spot symbols of the frozen spec
BARS_PER_DAY = 6                              # 4h bars

# ---- C1: type-I error correction -------------------------------------------------------------------------
ALPHA_TARGET = 0.05                           # the guaranteed bound on the realised type-I error
ALPHA = 0.035                                 # NOMINAL one-sided alpha of the spending function (amendment C1)
ALPHA_V1 = 0.05                               # registered v1 value (superseded; kept for traceability)

# ---- C2: information timing ------------------------------------------------------------------------------
MAX_DAYS = 730                                # planned maximum information: 730 observed UTC days
LOOKS_DAYS = (365, 730)                       # looks at CALENDAR days 365 and 730 after FIRST_DAY
INTERIM_DAYS = 182                            # interim at calendar day 182 (harm / futility only)

MIN_DAYS, MIN_TRADES = 365, 30                # decidability: calendar days elapsed and forward trades
MAX_MISSING_BAR_SHARE = 0.05                  # missing 4h bars / expected bars (3 symbols x 6 x calendar days)
SR_ALT = 1.0                                  # design alternative (annualised net Sharpe) for power / futility
FUTILITY_CP = 0.10                            # non-binding futility: conditional power < 10% under SR_ALT
HARM_Z = -2.326                               # non-binding harm: interim z <= -2.326
HARM_DRAWDOWN = 0.25                          # hard stop: drawdown from all-time-high equity >= 25%
ECON_MIN_SHARPE, ECON_MAX_DD = 0.5, 0.25      # economic relevance (descriptive classification)
BOOT_BLOCK, BOOT_REPS, BOOT_SEED = 21, 2000, 20261130   # secondary (descriptive) comparison with the benchmark
ANNUALISATION = 365                           # crypto trades every day; rf = 0 (cash earns 0 in the simulation)
ACF_LAGS = 5                                  # C4: reported autocorrelations of daily returns

# C4: false-stop diagnostics from the amendment-1 calibration simulation
# (research_log/forward_audit/audit2_results.json; nominal alpha 0.035, HAC nw_auto, 40,000 H0 paths per
# scenario, 8,000 paths per power cell). Filled from that run; reported with every evaluation.
SIM_DIAGNOSTICS: dict = {
    "SR1.0": {
        "false_futility": [
            0.077,
            0.116
        ],
        "false_harm": [
            0.001,
            0.005
        ],
        "power_by_24m_with_interim_rules": [
            0.245,
            0.359
        ]
    },
    "SR1.5": {
        "false_futility": [
            0.038,
            0.077
        ],
        "false_harm": [
            0.0,
            0.002
        ],
        "power_by_24m_with_interim_rules": [
            0.444,
            0.645
        ]
    },
    "SR2.0": {
        "false_futility": [
            0.018,
            0.05
        ],
        "false_harm": [
            0.0,
            0.001
        ],
        "power_by_24m_with_interim_rules": [
            0.634,
            0.848
        ]
    },
    "interim_false_harm_H0": [
        0.0111,
        0.019
    ],
    "interim_futility_stop_H0": [
        0.234,
        0.244
    ],
    "source": "research_log/forward_audit/audit2_results.json + audit2_gap_precision.json",
    "type1_ar03_with_5pct_missing_days": {
        "ci95_upper": 0.0464,
        "size": 0.0454
    },
    "type1_gs_by_scenario": {
        "ar1_01": {
            "ci95_upper": 0.0423,
            "size": 0.0403
        },
        "ar1_03": {
            "ci95_upper": 0.048,
            "size": 0.0459
        },
        "combo": {
            "ci95_upper": 0.0404,
            "size": 0.0384
        },
        "garch": {
            "ci95_upper": 0.0389,
            "size": 0.037
        },
        "iid": {
            "ci95_upper": 0.04,
            "size": 0.0381
        },
        "t3": {
            "ci95_upper": 0.0382,
            "size": 0.0363
        }
    }
}


# ---- normal distribution helpers (no scipy) -------------------------------------------------------------
def phi(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2 * math.pi)


def Phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def Phi_inv(p: float) -> float:
    lo, hi = -12.0, 12.0
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if Phi(mid) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def p_cont_then_cross(c1: float, c2: float, rho: float, drift1: float = 0.0, drift2: float = 0.0,
                      n: int = 20001) -> float:
    """P(Z1 < c1, Z2 >= c2) for (Z1, Z2) bivariate normal, unit variances, correlation rho, means
    (drift1, drift2). Simpson integration over z1 on [drift1 - 12, c1]."""
    a, b = drift1 - 12.0, c1
    if b <= a:
        return 0.0
    if n % 2 == 0:
        n += 1
    z = np.linspace(a, b, n)
    s = math.sqrt(1 - rho * rho)
    f = np.array([phi(x - drift1) * (1 - Phi((c2 - drift2 - rho * (x - drift1)) / s)) for x in z])
    h = (b - a) / (n - 1)
    return float(h / 3 * (f[0] + f[-1] + 4 * f[1:-1:2].sum() + 2 * f[2:-1:2].sum()))


# ---- alpha spending and boundaries ----------------------------------------------------------------------
def spend(t: float, alpha: float = ALPHA) -> float:
    """Lan-DeMets O'Brien-Fleming-type spending for a one-sided level alpha:
    alpha*(t) = 2 - 2 Phi(z_{1-alpha/2} / sqrt(t)); alpha*(1) = alpha."""
    if t <= 0:
        return 0.0
    t = min(1.0, t)
    return 2 - 2 * Phi(Phi_inv(1 - alpha / 2) / math.sqrt(t))


def final_boundary(alpha1_spent: float, c1: float, rho: float, alpha: float = ALPHA) -> float:
    """c2 solving P(Z1 < c1, Z2 >= c2 | H0) = alpha - alpha1_spent with corr(Z1, Z2) = rho (C2: rho from
    the ACTUAL observation schedule, rho = sqrt(T1_obs / T2_obs))."""
    target = alpha - alpha1_spent
    lo, hi = 0.0, 6.0
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if p_cont_then_cross(c1, mid, rho) > target:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def boundaries(t1: float = LOOKS_DAYS[0] / MAX_DAYS, alpha: float = ALPHA, first_look_held: bool = True,
               rho: float | None = None) -> dict:
    """Critical z-values. Look 1 at information fraction t1 = T1_obs / 730 spends spend(t1); the final
    look spends exactly the remainder with correlation rho (default: planned schedule sqrt(t1)).
    If the first look is not held (not decidable), the final look uses the full alpha: c2 = z_{1-alpha}."""
    if not first_look_held:
        return {"alpha1": 0.0, "c1": math.inf, "alpha2_incremental": alpha, "c2": Phi_inv(1 - alpha),
                "alpha_total": alpha, "rho": None}
    a1 = spend(t1, alpha)
    c1 = Phi_inv(1 - a1)
    rho = math.sqrt(t1) if rho is None else rho
    c2 = final_boundary(a1, c1, rho, alpha)
    return {"alpha1": a1, "c1": c1, "alpha2_incremental": alpha - a1, "c2": c2, "rho": rho,
            "alpha_total": a1 + p_cont_then_cross(c1, c2, rho), "nominal_p_final": 1 - Phi(c2)}


def information(t_obs_days: int) -> float:
    """C2: information fraction = observed UTC days with >= 1 bar / 730 (capped at 1)."""
    return min(1.0, t_obs_days / MAX_DAYS)


def power(sr_annual: float, t1: float = LOOKS_DAYS[0] / MAX_DAYS, n_final_days: int = MAX_DAYS) -> dict:
    """Design power (iid approximation; HAC inflation and costs ignored): E[Z(n)] = SR * sqrt(n / 365)."""
    b = boundaries(t1)
    d1 = sr_annual * math.sqrt(t1 * n_final_days / ANNUALISATION)
    d2 = sr_annual * math.sqrt(n_final_days / ANNUALISATION)
    p1 = 1 - Phi(b["c1"] - d1)
    p2 = p_cont_then_cross(b["c1"], b["c2"], b["rho"], d1, d2)
    fixed12 = 1 - Phi(Phi_inv(1 - ALPHA) - sr_annual * math.sqrt(LOOKS_DAYS[0] / ANNUALISATION))
    return {"sr": sr_annual, "p_success_12m": p1, "p_success_by_24m": p1 + p2, "fixed_single_look_12m": fixed12}


def days_needed(sr_annual: float, alpha: float = ALPHA, power_: float = 0.80) -> float:
    """Days for a single one-sided fixed-sample test (iid approximation)."""
    return ((Phi_inv(1 - alpha) + Phi_inv(power_)) / sr_annual) ** 2 * ANNUALISATION


def conditional_power(z_interim: float, t_interim: float, sr_alt: float = SR_ALT, c2: float | None = None) -> float:
    """Probability of ending above the FINAL boundary c2 under the design alternative, given the interim
    z (B-value method; an intermediate efficacy look is ignored, which makes it a lower bound).
    t_interim = information(T_obs) (C2)."""
    c2 = boundaries()["c2"] if c2 is None else c2
    theta = sr_alt * math.sqrt(MAX_DAYS / ANNUALISATION)        # E[Z(1)] under the alternative (iid)
    b_t = z_interim * math.sqrt(t_interim)
    return 1 - Phi((c2 - b_t - theta * (1 - t_interim)) / math.sqrt(1 - t_interim)) if t_interim < 1 else float(z_interim >= c2)


# ---- the primary statistic ------------------------------------------------------------------------------
def nw_lags(n_days: int) -> int:
    """Newey-West (1994) automatic rule: floor(4 (T/100)^(2/9))."""
    return int(math.floor(4 * (n_days / 100) ** (2 / 9)))


def hac_z(daily_net_returns: np.ndarray) -> dict:
    """z = mean / SE_HAC (Bartlett kernel, lags nw_lags(T)); annualised Sharpe = mean / sd * sqrt(365);
    lr_var_ratio = HAC long-run variance / sample variance (C4 diagnostic)."""
    r = np.asarray(daily_net_returns, float)
    r = r[np.isfinite(r)]
    T = len(r)
    if T < 30 or r.std(ddof=1) == 0:
        return {"z": float("nan"), "T": T, "lags": None, "sharpe": float("nan"), "lr_var_ratio": float("nan")}
    e = r - r.mean()
    L = nw_lags(T)
    g0 = float(e @ e) / T
    s = g0
    for k in range(1, L + 1):
        s += 2 * (1 - k / (L + 1)) * float(e[k:] @ e[:-k]) / T
    z = float(r.mean() / math.sqrt(s / T)) if s > 0 else float("nan")
    return {"z": z, "T": T, "lags": L, "sharpe": float(r.mean() / r.std(ddof=1) * math.sqrt(ANNUALISATION)),
            "lr_var_ratio": s / g0 if g0 > 0 else float("nan")}


def autocorr(daily_net_returns: np.ndarray, lags: int = ACF_LAGS) -> list[float]:
    """C4: sample autocorrelations rho_1 .. rho_lags of the daily returns."""
    r = np.asarray(daily_net_returns, float)
    r = r[np.isfinite(r)]
    e = r - r.mean() if len(r) else r
    den = float(e @ e)
    return [float(e[k:] @ e[:-k]) / den if den > 0 and len(e) > k else float("nan") for k in range(1, lags + 1)]


# ---- C2 / C3: schedule, daily returns, missing bars, trades, hard stop --------------------------------------
def _ts(x):
    """Timestamp in UTC (a naive value is interpreted as UTC)."""
    import pandas as pd
    t = pd.Timestamp(x)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def look_end(days: int):
    """Exclusive end (UTC) of the evaluation window of a look at calendar day `days`."""
    import pandas as pd
    return pd.Timestamp(FIRST_DAY, tz="UTC") + pd.Timedelta(days=days)


def daily_returns(equity, end=None):
    """Daily net returns from the per-bar equity (forward bars with open time > START and < end), per UTC
    day: last equity of the day / last equity of the previous observed day (the START bar for the first
    day) - 1. Days without any bar produce no row (C2: they reduce T_obs, they are never filled)."""
    import pandas as pd
    eq = equity.sort_index()
    start = pd.Timestamp(START)
    ref = eq[eq.index <= start]
    if not len(ref):
        raise ValueError("no equity at/before START: the run must include the pre-start bar")
    fwd = eq[(eq.index > start) & ((eq.index < _ts(end)) if end is not None else True)]
    last = fwd.groupby(fwd.index.floor("D")).last()
    prev = pd.concat([pd.Series([float(ref.iloc[-1])], index=[start]), last]).shift(1).iloc[1:]
    return last / prev.to_numpy() - 1


def missing_bar_share(histories: dict, end) -> dict:
    """C3: expected = len(SYMBOLS) x 6 x calendar days in [FIRST_DAY, end); present = bars on the exact 4h
    grid with a finite close in the histories of the spec symbols; missing = expected - present."""
    import pandas as pd
    first = pd.Timestamp(FIRST_DAY, tz="UTC")
    end = _ts(end)
    grid = pd.date_range(first, end - pd.Timedelta(hours=4), freq="4h", tz="UTC")
    expected = present = 0
    per = {}
    for sym in SYMBOLS:
        key = sym.replace("USDT", "")
        df = histories.get(key, histories.get(sym))
        have = 0
        if df is not None:
            idx = df.index[df["close"].notna()] if "close" in df else df.index
            have = int(pd.DatetimeIndex(idx).isin(grid).sum())
        per[key] = {"expected": len(grid), "present": have}
        expected += len(grid)
        present += have
    return {"expected": expected, "present": present, "missing": expected - present,
            "share": (expected - present) / expected if expected else float("nan"), "per_symbol": per}


def damage_check(equity, initial_cash: float, halted_bars: list | None = None, end=None) -> dict:
    """C3 hard stop: reference = all-time-high of account equity since the start of the run (initial cash,
    then the running maximum of the per-bar equity, exactly as RiskManager.all_time_high), measured at
    EVERY 4h bar close from START up to `end` (not only at evaluation dates). Triggered when
    1 - equity / ATH >= 0.25 on any bar, or when the engine's own `halted` flag was set on any forward bar.
    Missing data cannot clear a trigger: the path is re-checked over the full window at every evaluation,
    and a gap is reported as 'incomplete' rather than 'no damage'."""
    import pandas as pd
    eq = equity.sort_index()
    if end is not None:
        eq = eq[eq.index < _ts(end)]
    ath = np.maximum.accumulate(np.maximum(eq.to_numpy(float), initial_cash))
    dd = 1 - eq.to_numpy(float) / ath
    fwd = eq.index > pd.Timestamp(START)
    hit = fwd & (dd >= HARM_DRAWDOWN - 1e-12)
    first = eq.index[hit][0] if hit.any() else None
    halted = [t for t in (halted_bars or []) if pd.Timestamp(t) > pd.Timestamp(START)]
    return {"triggered": bool(hit.any() or halted), "first_bar_drawdown": None if first is None else str(first),
            "first_bar_engine_halt": None if not halted else str(min(pd.Timestamp(t) for t in halted)),
            "max_drawdown_forward": float(dd[fwd].max()) if fwd.any() else 0.0,
            "consistent": bool(hit.any()) == bool(halted)}


def forward_extract(entry, histories: dict, end=None) -> dict:  # pragma: no cover - only at evaluation dates
    """Replay the frozen candidate exactly like league.engine_run (same config, venue and run call) and
    snapshot, per bar: equity, the venue trade counter and the risk manager's hard-stop flag.
    Trades (C3) = venue.trades at the last snapshot before `end` minus venue.trades at the last bar <= START."""
    return _extract(entry, histories, end)


def _extract(entry, histories: dict, end=None) -> dict:
    import pandas as pd
    from ..core.venue import SimSpotVenue
    from ..orchestrator import Orchestrator
    from .league import engine_config
    spec = entry.spec
    if spec.get("perps"):
        raise ValueError("forward_eval covers the spot candidate only")
    cfg = engine_config(spec)
    cap = float(spec.get("initial_cash", 10_000.0))
    venue = SimSpotVenue(cap, cfg.execution.fee_bps, cfg.execution.slippage_bps)
    orch = Orchestrator(cfg, venue=venue)
    orch.asset = next(iter(histories))
    start = pd.Timestamp(entry.registered_at)
    end = _ts(end) if end is not None else None
    snaps = []

    def snap(state):
        snaps.append((pd.Timestamp(state["timestamp"]), float(state["equity"]), int(venue.trades),
                      bool(orch.risk.halted)))

    orch.run(histories, start=0, trade_after=start, on_step=snap)
    idx = pd.DatetimeIndex([s[0] for s in snaps])
    eq = pd.Series([s[1] for s in snaps], index=idx)
    trades = pd.Series([s[2] for s in snaps], index=idx)
    halted = pd.Series([s[3] for s in snaps], index=idx)
    keep = idx < end if end is not None else np.ones(len(idx), bool)
    at_start = trades[idx <= start]
    t0 = int(at_start.iloc[-1]) if len(at_start) else 0
    t1 = int(trades[keep].iloc[-1]) if keep.any() else t0
    return {"equity": eq[keep], "returns": eq.pct_change().fillna(0.0)[keep], "trades_forward": t1 - t0,
            "trades_at_start": t0, "halted_bars": [str(t) for t in halted[keep & (halted.to_numpy())].index],
            "initial_cash": cap}


# ---- decisions ------------------------------------------------------------------------------------------
def decide_interim(z: float, t: float, halted: bool) -> str:
    """6-month interim: ONLY 'stop: harm', 'stop: futility' or 'continue'. Never success."""
    if halted or (np.isfinite(z) and z <= HARM_Z):
        return "stop: harm"
    if np.isfinite(z) and conditional_power(z, t) < FUTILITY_CP:
        return "stop: futility"
    return "continue"


def decidable(calendar_days: int, n_trades: int, missing_bar_share_: float, z: float, min_days: int = MIN_DAYS) -> bool:
    """Decidable when the look's calendar day is reached (>= 365 for look 1 / any formal decision, >= 730 for
    the final look), >= 30 forward trades, <= 5% missing bars and a finite statistic."""
    return (calendar_days >= min_days and n_trades >= MIN_TRADES and missing_bar_share_ <= MAX_MISSING_BAR_SHARE
            and bool(np.isfinite(z)))


def decide_look(look: int, z: float, n_days: int, n_trades: int, missing_bar_share: float,
                first_look_held: bool = True, t1_obs: int | None = None, t2_obs: int | None = None) -> str:
    """look 1 (calendar day 365) or 2 (calendar day 730, final). n_days = calendar days elapsed (C2).
    Boundaries: look 1 at t1 = t1_obs/730 (default planned 365); look 2 with rho = sqrt(t1_obs/t2_obs)
    (default planned sqrt(365/730)). Returns 'success', 'continue' (look 1 only), 'not successful'
    (look 2) or 'not decidable'."""
    if not decidable(n_days, n_trades, missing_bar_share, z, LOOKS_DAYS[look - 1]) or \
            (look == 2 and t1_obs is not None and t2_obs is not None and t2_obs <= t1_obs):
        return "not decidable" if look == 2 else "not decidable (look 1 skipped; alpha carried to the final look)"
    t1 = information(t1_obs) if t1_obs is not None else LOOKS_DAYS[0] / MAX_DAYS
    rho = math.sqrt(t1_obs / t2_obs) if (t1_obs is not None and t2_obs) else None
    b = boundaries(t1, first_look_held=first_look_held, rho=rho)
    if look == 1:
        return "success" if z >= b["c1"] else "continue"
    return "success" if z >= b["c2"] else "not successful"


# ---- C4: the evaluation record --------------------------------------------------------------------------
def evaluation_record(kind: str, daily: np.ndarray, calendar_days: int, n_trades: int, missing_share: float,
                      damage: dict, first_look_held: bool = True, t1_obs: int | None = None) -> dict:
    """Everything recorded at every evaluation (interim, look 1, look 2, and descriptively monthly)."""
    st = hac_z(daily)
    t = information(st["T"])
    cp = conditional_power(st["z"], t) if np.isfinite(st["z"]) and t < 1 else float("nan")
    harm = bool(damage.get("triggered")) or (np.isfinite(st["z"]) and st["z"] <= HARM_Z)
    rec = {"kind": kind, "calendar_days": calendar_days, "T_obs": st["T"], "information": t, "z": st["z"],
           "lags": st["lags"], "sharpe": st["sharpe"], "lr_var_ratio": st["lr_var_ratio"],
           "autocorr": autocorr(daily), "missing_bar_share": missing_share, "trades": n_trades,
           "conditional_power": cp, "damage": damage,
           "decidable": decidable(calendar_days, n_trades, missing_share, st["z"],
                                  {"look1": LOOKS_DAYS[0], "look2": LOOKS_DAYS[1]}.get(kind, MIN_DAYS)),
           "sim_diagnostics": SIM_DIAGNOSTICS}
    if kind == "interim":
        rec["harm_stop"] = harm
        rec["futility_stop"] = (not harm) and np.isfinite(cp) and cp < FUTILITY_CP
        rec["decision"] = decide_interim(st["z"], t, bool(damage.get("triggered")))
    elif kind in ("look1", "look2"):
        rec["harm_stop"] = bool(damage.get("triggered"))
        rec["futility_stop"] = False
        rec["decision"] = decide_look(1 if kind == "look1" else 2, st["z"], calendar_days, n_trades, missing_share,
                                      first_look_held, t1_obs=t1_obs if kind == "look2" else st["T"],
                                      t2_obs=st["T"] if kind == "look2" else None)
    else:                                                                     # monthly: descriptive only
        rec["harm_stop"] = bool(damage.get("triggered"))
        rec["futility_stop"] = False
        rec["decision"] = "descriptive only"
        rec["z"] = None                                                        # no z / p outside the looks
    return rec


def criteria_dict() -> dict:
    """The registered numbers (the v2 JSON next to the amendment must equal this)."""
    b = boundaries()
    return {"version": 2, "amends": "forward_protocol_ensemble_div10.md (v1)",
            "candidate": CANDIDATE, "benchmark": BENCHMARK, "code_hash": CODE_HASH, "spec_hash": SPEC_HASH,
            "start": START, "first_day": FIRST_DAY, "symbols": list(SYMBOLS),
            "alpha_target_type1": ALPHA_TARGET, "alpha_nominal": ALPHA, "alpha_v1_superseded": ALPHA_V1,
            "looks_calendar_days": list(LOOKS_DAYS), "information": "observed UTC days with >= 1 bar / 730",
            "max_information_days": MAX_DAYS, "information_fraction_look1_planned": LOOKS_DAYS[0] / MAX_DAYS,
            "spending": "Lan-DeMets O'Brien-Fleming type",
            "alpha1": round(b["alpha1"], 6), "c1": round(b["c1"], 4), "alpha2_incremental": round(b["alpha2_incremental"], 6),
            "c2": round(b["c2"], 4), "c2_rule": "recomputed at the final look with rho = sqrt(T1_obs/T2_obs)",
            "c2_if_look1_not_held": round(Phi_inv(1 - ALPHA), 4),
            "interim_calendar_days": INTERIM_DAYS, "harm_z": HARM_Z, "harm_drawdown": HARM_DRAWDOWN,
            "harm_reference": "all-time-high account equity since run start (initial cash), every 4h bar close",
            "futility_conditional_power": FUTILITY_CP, "sr_alternative": SR_ALT,
            "min_calendar_days": MIN_DAYS, "min_trades": MIN_TRADES,
            "trades_definition": "venue.trades at the last bar before the look end minus venue.trades at the last bar <= START",
            "max_missing_bar_share": MAX_MISSING_BAR_SHARE,
            "missing_bar_denominator": "3 spot symbols x 6 bars x calendar days in [first_day, look end)",
            "statistic": "one-sided HAC z of the mean daily net return (Bartlett, lags floor(4(T/100)^(2/9)))",
            "annualisation_days": ANNUALISATION, "risk_free_rate": 0.0, "acf_lags": ACF_LAGS,
            "economic_relevance": {"min_net_sharpe": ECON_MIN_SHARPE, "max_drawdown": ECON_MAX_DD, "cagr_positive": True},
            "secondary": {"comparison": "candidate vs benchmark, same days, paired moving-block bootstrap, descriptive only",
                          "block": BOOT_BLOCK, "reps": BOOT_REPS, "seed": BOOT_SEED},
            "sim_diagnostics": SIM_DIAGNOSTICS}
