# Audit 2: forward protocol amendment 1 (C1–C4), 30-11-2026

**Scope:** verify that the conditions C1–C4 from `forward_protocol_independent_audit.md` are implemented
in the amendment, the v2 criteria and `forward_eval.py`, without changing the candidate, the benchmark,
the strategy or other research methodology.

**Independence caveat:** this audit was produced by the same agent that implemented the amendment.
Independence comes from separate code paths:
- the boundaries are recomputed with Acklam/Gauss-Legendre, against Bisection/Simpson in
  `forward_eval`;
- the generators and the HAC statistic are reimplemented in `research_log/forward_audit/`.

**A human or second-reviewer check is recommended before the forward evaluation is relied upon.**

| Artefact | SHA-256 |
|---|---|
| Amendment `forward_protocol_ensemble_div10_amendment_1.md` | `dc495b43…07cf3` |
| v2 criteria `forward_protocol_ensemble_div10_v2.json` | `829dcf7d…1feaf4` |
| `crypto_ai/research/forward_eval.py` | `1f2e2999…f0eb7` |
| v1 protocol (unchanged) | `152c21c4…77da` |
| v1 JSON (unchanged) | `0dc9852d…0aa2` |
| `research_log/forward_audit/audit2_results.json` | `d8331da4…8faf` |
| `research_log/forward_audit/audit2_gap_precision.json` | `b2c2b05c…185c0` |

**Register:** `forward-protocol-ensemble-div10-amendment-1-20261130` (n_trials = 0) holds all of these
hashes.

**Reproduce:**
- `python3 research_log/forward_audit/audit2_sim.py` (≈ 60 s; seeds 20281130 + offsets);
- `python3 research_log/forward_audit/audit2_gap_precision.py` (seed 20291130 + k).

## Verdict

| Condition | Result | Basis |
|---|---|---|
| **C1** type-I correction | **PASS** | nominal α 0.035; c₁ = 2.7626 and c₂ = 1.8240 (independent: 2.762638 / 1.823980); every upper 95% CI bound < 0.05 |
| **C2** information timing | **PASS** | one definition in the code, the amendment and the v2 JSON; c₂ recomputed with the actual ρ; tested |
| **C3** protocol completeness | **PASS** | trades, missing-bar denominator and hard stop defined, implemented and tested; the extraction is in exact parity with `engine_run` (synthetic) |
| **C4** monitoring and reporting | **PASS** | `evaluation_record` contains every required field, including the false-stop diagnostics |
| **Overall** | **PASS** | subject to the independence caveat above and the residual points in §5 |

## 1. C1: boundaries and realised type-I error

| | `forward_eval` | Independent recomputation |
|---|---|---|
| α*(0.5) at nominal 0.035 | 0.0028668 | 0.0028668 |
| c₁ | 2.7626378 | 2.7626378 |
| c₂ (ρ = √0.5) | 1.8239796 | 1.8239796 |
| Total nominal α | 0.0350000 | 0.0350000 |
| c₂, look 1 not held | 1.8119107 | 1.8119107 |

**Realised type-I error** of the full procedure: HAC `nw_auto` at days 365/730, 40,000 H0 paths per
scenario, Wilson 95% CI.

| Scenario | Size | 95% CI | corr(Z₁, Z₂) |
|---|---|---|---|
| iid | 0.0381 | [0.0363, 0.0400] | 0.710 |
| AR(1) 0.1 | 0.0403 | [0.0384, 0.0423] | 0.708 |
| AR(1) 0.3 | 0.0459 | [0.0439, 0.0480] | 0.706 |
| GARCH(1,1) | 0.0370 | [0.0352, 0.0389] | 0.705 |
| Student-t(3) | 0.0363 | [0.0345, 0.0382] | 0.703 |
| Combined | 0.0384 | [0.0366, 0.0404] | 0.702 |

**All upper bounds are below 0.05.**

**Other lag settings** (not registered; shown for sensitivity):
- Lag 10 and lag 20 stay ≤ 0.0452 (upper bound ≤ 0.0473).
- **Lag 0** (an iid standard error) would fail: 0.052 at AR 0.1, 0.098 at AR 0.3 and 0.053 combined.

This confirms the registered HAC choice.

## 2. C2: timing and the actual-schedule boundary

**Definitions:**
- looks on calendar days 182, 365 and 730 after 2026-11-29 00:00 UTC (window ends 2027-05-30,
  2027-11-29 and 2028-11-28, exclusive);
- information = observed UTC days with at least one bar, divided by 730;
- look 1 spends α*(T₁/730);
- the final look spends the remainder with ρ = √(T₁/T₂).

**Planned schedule:** ρ = 0.70711 and c₂ = 1.82398.

**Gap simulation** (≈ 5% of days removed in blocks of 1–3 days; boundaries from the actual schedule):

| Case | Size | 95% CI |
|---|---|---|
| iid, T₁/T₂ = 350/699 | 0.0374 | [0.0349, 0.0401] |
| GARCH, T₁/T₂ = 347/699 | 0.0383 | [0.0357, 0.0410] |
| AR 0.3, first run (20,000 paths) | 0.0477 | [0.0448, 0.0507] |
| AR 0.3, precision re-run (4 × 40,000 paths, fresh seeds, four gap patterns) | 0.0454 | [0.0444, 0.0464] |

Both AR 0.3 runs are reported. The first one's upper bound touched 0.05 within simulation noise; the
pooled estimate is clearly below 0.05.

**Edge cases:**
- the final look is "not decidable" before calendar day 730;
- the final look is "not decidable" when T₂,obs ≤ T₁,obs (ρ ≥ 1).

## 3. C3: completeness

| Item | Definition | Test |
|---|---|---|
| Trades | `venue.trades` at the last bar before the look end, minus the value at the last bar ≤ START, both snapshotted per bar in `forward_extract`. `engine_run` is not relied upon | parity with `league.engine_run` (identical equity path, |Δ| ≤ 1e-9); 0 trades before START; the count increases with the window |
| Missing bars | 3 × 6 × calendar days on the exact 4h grid; a NaN close counts as missing; > 5% means not decidable | a full window gives 0; one day of SOL plus one ETH bar gives exactly 7/180 |
| Hard stop | ATH = max(initial cash, running maximum of the per-bar equity), as `RiskManager.all_time_high`; checked at every 4h close over the full path from START at every evaluation; trigger at ≥ 25% (same ≥ as the engine) or the engine's `halted` flag; permanent; a gap means "incomplete", never "no damage" | triggers exactly at 25.0%; not before; a gap does not hide it (the catch-up bar); the reference is the initial cash; the engine flag alone triggers and a mismatch is flagged |

**Limitation:** intrabar lows are not used, consistent with the frozen engine (`intrabar_stops = false`).

## 4. C4: monitoring and false-stop diagnostics

**`evaluation_record`** (interim, look 1, look 2 and monthly) records:
- calendar days, T_obs and information;
- z, the lags and the Sharpe; monthly records carry no z;
- the long-run/sample variance ratio;
- the ACF of the daily returns at lags 1–5;
- the missing-bar share and the trade count;
- conditional power, the futility and harm decisions, and the full damage check;
- decidability and the decision;
- `SIM_DIAGNOSTICS` (from `audit2_results.json`).

**False-stop and power diagnostics** (simulation; nominal 0.035; `nw_auto`; 8,000 paths per cell):

| | Net Sharpe 0 (H₀) | 1.0 | 1.5 | 2.0 |
|---|---|---|---|---|
| Harm stop at the interim | 1.1–1.9% (nominal 1%) | 0.1–0.5% | 0.0–0.2% | 0.0–0.1% |
| Futility stop at the interim | 23–24% (desired) | 7.7–11.6% | 3.8–7.7% | 1.8–5.0% |
| Success at 12 months | 0.32–0.66% (nominal 0.29%) | 3.6–5.0% | 7.9–12.8% | 13.9–27.8% |
| Success by 24 months, without the interim rules | = size | 25.0–36.4% | 45.3–65.2% | 64.6–85.5% |
| Success by 24 months, with the interim rules | ≤ size | 24.5–35.9% | 44.4–64.5% | 63.4–84.8% |

**Days to 80% power** (single look at α 0.035; simulation, first grid point / analytic iid):

| Scenario | SR 1.0 | SR 1.5 | SR 2.0 |
|---|---|---|---|
| iid | 2,920 / 2,570 | 1,460 / 1,142 | 730 / 643 |
| AR 0.1 | 3,650 | 1,460 | 1,095 |
| AR 0.3 | > 3,650 (0.72 at 3,650) | 2,190 | 1,460 |
| GARCH | 2,920 | 1,460 | 730 |
| t3 | 2,555 | 1,460 | 730 |
| Combined | 3,650 | 1,460 | 730 |

## 5. Residual points (not blocking; recorded for the reviewer)

1. **Power.** The design has meaningful power only at a true net Sharpe of about 2. The futility rule
   now stops 7.7–11.6% of true-Sharpe-1.0 paths at month 6; that is higher than under v1, because c₂ is
   higher. A "not successful" verdict is weak evidence. This is stated in the amendment.
2. **Scenario coverage.** C1 is calibrated for |AR(1)| ≤ 0.3, GARCH and t3. If the realised lag-1
   autocorrelation of daily returns (now recorded by C4) clearly exceeds 0.3, the type-I guarantee is
   not covered by this calibration. **Recommendation:** treat an ACF(1) > 0.3 at a look as a reported
   caveat. Adding a rule would need a further amendment before that look.
3. **Extraction validated on synthetic data only.** `forward_extract` matches `engine_run` exactly on
   synthetic histories. On real data it will first run at an evaluation date.
4. **Monthly damage monitoring needs forward data.** Running the C3 hard-stop check monthly requires the
   league data updates, which have not started (by instruction).
5. **Self-audit.** See the caveat at the top.

## 6. Unchanged and confirmations

- **No changes** to the candidate or benchmark (`verify_entry`: spec and code unchanged for both); to
  `forward/league.json` or `candidates/` (md5-equal); or to `crypto_ai/core`, `strategies`, `agents`,
  `execution`, `orchestrator.py`, `config.py`, `league.py` or `config/` (no git diff).
- **v1 protocol and v1 JSON:** byte-identical, with their register line intact.
- **Tests:** the full suite has 532 passed (`tests/test_forward_protocol.py`: 17, all synthetic).
- **Forward test:** **0 forward candles**. The newest local 4h candle opens 2026-11-28 20:00 UTC, the
  start time. No network was used, no data was fetched, and the forward test was not started.
- **Git:** no commit.
