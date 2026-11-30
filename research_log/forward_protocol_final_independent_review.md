# Final review: forward protocol Amendment 1, "BIN ensemble gediversifieerd (10)" (30-11-2026)

**Type:** read-only review.
- No source file, protocol parameter, registry line, candidate or benchmark was changed.
- No network was used, no forward observation was added and nothing was committed.

**Review scripts and results:** `research_log/forward_review/`. They use the development split only
(data < 2023-01-01, local cache). **No performance figure of the candidate is reported**; only structure,
parity, counts and simulated operating characteristics are.

> **Independence statement (read first).** This review was produced by the same AI agent and session
> lineage that wrote v1, Amendment 1 and audit 2. Its independence is limited to:
> - new code paths: own HAC, boundary integration, MC, CP and bootstrap;
> - new evidence that the earlier audits did not use: real development data, the candidate's own return
>   structure, and AR > 0.3.
>
> **It is not an independent human review.** Treat it as a skeptical second pass, not as external
> validation.

## 1. Verdict: **PASS WITH CONDITIONS**

There are **no critical findings**:
- The boundaries are correct.
- The realised type-I error of the registered procedure stays below 0.05 on every realistic H₀ tested,
  including a bootstrap of the candidate's own zero-inflated, heavy-tailed return structure.
- The extraction is exactly correct on real data.

**Three major findings** must be resolved by a pre-specified Amendment 2 **before 2027-05-30** (the interim
look), or for R2 before the first forward data are loaded for any evaluation:
- the interim harm rule is not the 1% test it is presented as (M1);
- type-I control fails if ACF(1) > 0.4, and no rule exists (M2);
- the registration is not anchored (M3).

| # | Severity | Finding |
|---|---|---|
| M1 | **Major** | The interim HAC-z harm stop (z ≤ −2.326, "nominal 1%") fires on **7.8–24.9%** of H₀ paths with the candidate's real return structure, and on **4.8%** at a true net Sharpe of 1.0 |
| M2 | **Major** | There is no pre-specified rule for ACF(1) > 0.30. The registered procedure exceeds 0.05 from AR ≈ 0.4: 0.0503 [0.0482, 0.0525] at AR 0.4, 0.0534–0.0564 at AR 0.5 and 0.0655 at AR 0.6 |
| M3 | **Major** | The registration is not anchored. All protocol artefacts are untracked or uncommitted, the registry file is mutable, and the hash tests are self-referential |
| m1 | Minor | False futility at a true Sharpe of 1.0 on the real structure is **17.2%**, against the 7.7–11.6% stated in the amendment and `SIM_DIAGNOSTICS` |
| m2 | Minor | The interim has no decidability condition (minimum trades or missing bars). z can rest on a handful of trades |
| m3 | Minor | The gap simulation deletes days, but the implementation merges them into multi-day returns. Real gaps are intraday. The conclusion is unaffected; the model is unrealistic |
| m4 | Minor | The outcome when the **final** look is "not decidable" is not specified (extension? inconclusive?) |
| m5 | Minor | Hard-stop semantics: detection happens at 4h closes and overshoots the threshold. Engine (pre-trade) and reconstruction (post-trade) equity differ by fees, so the `consistent` flag can be false at edge cases. There is no bypass |
| m6 | Minor | Disclosure: both registrations postdate START, and the workspace holds post-START market data (Velocity perps, not the candidate's feed) |
| m7 | Minor | v1 power table (41% at SR 1 by 24 months) is superseded but not marked as such in v1; the amendment's table (25–36%) and this review (21%) differ |
| i1–i6 | Informational | Verified items (§3) and the interpretation of non-significance (§4E) |

## 2. Registry and zero-observation integrity

| Check | Result |
|---|---|
| v1 protocol `forward_protocol_ensemble_div10.md` | sha256 `152c21c4…77da`, byte-identical; register line `forward-protocol-ensemble-div10-20261130` (2026-11-30 09:15 UTC), n_trials 0 |
| v1 JSON | `0dc9852d…0aa2`, unchanged |
| Amendment 1 / v2 JSON / `forward_eval.py` | `dc495b43…07cf3` / `829dcf7d…1feaf4` / `1f2e2999…f0eb7`; all three equal the hashes in register line `…-amendment-1-20261130` (14:17 UTC), n_trials 0, exactly one line each |
| v2 JSON equals `criteria_dict()` | yes (test passes) |
| `experiments.jsonl` diff vs HEAD `a559fda` | **+2 lines, 0 removed** (append-only) |
| Candidate and benchmark | `verify_entry`: spec_unchanged and code_unchanged for both; code hash `c5aa5a7e…`, spec hash `8e02e51a…` as in `forward_eval.py:26-27`; registered_at 2026-11-28 20:00 UTC |
| Protected paths | `git diff HEAD` is empty for `forward/`, `candidates/`, `crypto_ai/{core,strategies,agents,execution}`, `orchestrator.py`, `config.py`, `league.py` and `config/` |
| Tests | `tests/test_forward_protocol.py`: 17 passed (re-run during this review) |
| **Forward observations** | **0.** The candidate's feed is `league.binance_histories` → `data_cache/binance/{spot,futures}/…/4h/`. The newest zip there is `*-4h-2026-11-28.zip`, last open time **2026-11-28 20:00 UTC** (= START) for BTC, ETH and SOL, spot and futures. No bar opens after START. The flat CSV `data_cache/binance_spot_*_4h.csv` ends 2026-11-26 20:00 |

## 3. Independent numerical verification

**Boundaries** (`review_stats.py`): own Acklam inverse, integration over the Z₂ axis and own spending
function.

| | `forward_eval` | Independent |
|---|---|---|
| α*(0.5) at 0.035 | 0.00286682 | 0.00286682 |
| c₁ | 2.7626378 | 2.7626378 |
| c₂ (ρ = √0.5) | 1.82397960 | 1.82397960 (Δ 6e-10) |
| Total α, MC (2·10⁷ antithetic draws) | 0.035 | 0.0349898, 95% CI [0.034909, 0.035070] |

**Correlation between looks:**
- theory √(365/730) = 0.7071;
- simulated corr(Z₁, Z₂) under HAC: 0.703–0.708 (AR scenarios) and 0.695 (trend H₀).

The bootstrap of real returns gives lower values: 0.69, 0.63 and 0.53 at mean blocks 5, 20 and 60. With
a lower correlation, the boundaries computed for ρ = 0.707 are **conservative**: the real joint
crossing probability is lower.

**Realised type-I error** of the registered procedure: HAC `nw_auto`, c₁ and c₂ as registered, Wilson
95% CI.

| H₀ scenario | Paths | Size | 95% CI |
|---|---|---|---|
| iid | 40,000 | 0.0374 | [0.0356, 0.0393] |
| AR 0.3 | 40,000 / 30,000 | 0.0456 / 0.0450 | [0.0435, 0.0476] / [0.0427, 0.0474] |
| **AR 0.4** | 40,000 / 30,000 | **0.0503 / 0.0493** | **[0.0482, 0.0525]** / [0.0469, 0.0518] |
| **AR 0.5** | 40,000 / 30,000 | **0.0534 / 0.0564** | **[0.0512, 0.0556] / [0.0538, 0.0590]** |
| **AR 0.6** | 40,000 | **0.0655** | **[0.0631, 0.0679]** |
| Trend strategy (GARCH-t(4) market, long-only 20-day trend, 50% zero days) | 30,000 / 20,000 | 0.0271 / 0.0279 | [0.0254, 0.0290] / [0.0257, 0.0302] |
| **Bootstrap, candidate's demeaned dev returns**, mean block 5 | 20,000 | 0.0221 | [0.0201, 0.0242] |
| Same, mean block 20 | 20,000 | 0.0242 | [0.0221, 0.0264] |
| Same, mean block 60 | 20,000 | 0.0292 | [0.0269, 0.0316] |

**Conditional power** (`review_interim.py`; t = 182/730, θ = 1.0·√2):

| Interim z | −1.5 | −1.0 | −0.5 | 0 | 0.5 | 1.0 |
|---|---|---|---|---|---|---|
| `forward_eval.conditional_power` | 0.04055 | 0.07267 | 0.12140 | 0.18946 | 0.27701 | 0.38072 |
| Own vectorised formula | identical | identical | identical | identical | identical | identical |
| MC of the B-process (2·10⁶ draws) | 0.04081 | 0.07275 | 0.12135 | 0.18921 | 0.27647 | 0.38128 |

- θ = SR·√(730/365) is the correct drift of Z(1).
- The futility boundary is CP < 0.10 ⇔ **interim z < −0.697**.

**Operating characteristics on the candidate's own structure** (stationary bootstrap, block 20, demeaned
and re-centred to the target Sharpe using the sample SD):

| True net Sharpe | Interim harm | Interim futility | Success with interim rules | Success without | Success at look 1 |
|---|---|---|---|---|---|
| 0 (H₀) | **17.9%** | 22.7% | 2.5% | 2.75% | 0.08% |
| 1.0 | **4.8%** | **17.2%** | 21.3% | 23.1% | 0.9% |
| 2.0 | 0.0% | 2.4% | 78.5% | 79.5% | 8.4% |

**Power, simulated** (`review_stats.py`; registered procedure, no interim rules):
- trend strategy at realised SR 0.81 / 1.78 / 2.82: 0.26 / 0.75 / 0.97;
- AR 0.4 at SR 1 / 2: 0.23 / 0.57.

## 4. Investigations A–E

### A. ACF(1) > 0.3: still defensible? → **only with a pre-specified rule (M2)**

**How likely is ACF(1) > 0.30 here?**

The real-data evidence says it is uncommon:
- **0 of 43** rolling 365-day development windows have ACF(1) > 0.30 (`review_realdata2_results.json`);
- 2.3% have |ACF(1)| > 0.30, all negative (H2 2022: −0.33 at 93% zero days);
- the full-period ACF at lags 1–5 is 0.06–0.09.

It is not excluded, however, and the current text only says "report a caveat" (audit 2 §5.2). **An
unspecified reaction at the look would be a post-hoc choice.**

**Variants tested:**

| Variant | Size at AR 0.5 | Size at AR 0.6 | Verdict |
|---|---|---|---|
| Andrews AR(1) plug-in bandwidth, always | 0.049 | – | Borderline |
| Weekly aggregation, always | 0.0505 | – | Borderline |
| **Rule R** (below), only when ACF(1) > 0.30 | **0.0411** | **0.0459** | Holds |

**Rule R** (`review_acf_rule.py`, 40,000 paths per cell):
- At each formal look, compute the sample ACF(1) of that look's observed daily returns.
- If it is > 0.30, the test statistic is z_R = min(z_NW-auto, z_Andrews-AR(1), z_weekly), where z_weekly
  is the NW-auto HAC z of non-overlapping 7-day sums.
- Otherwise use the registered z. Boundaries are unchanged.

**Proposed amendment text** (rule R; boundaries unchanged):

| H₀ | Registered | Rule R | Rule R 95% CI |
|---|---|---|---|
| iid | 0.0374 | 0.0374 (never active) | [0.0356, 0.0393] |
| AR 0.3 | 0.0456 | 0.0425 | [0.0406, 0.0445] |
| AR 0.4 | 0.0503 | 0.0415 | [0.0396, 0.0435] |
| AR 0.5 | 0.0534 | 0.0411 | [0.0392, 0.0431] |
| AR 0.6 | 0.0655 | 0.0459 | [0.0438, 0.0479] |
| Trend H₀ | 0.0279 | 0.0279 (active on 0.04%) | [0.0257, 0.0302] |

- **Power cost:** none at iid (SR 1: 0.345, SR 2: 0.843, unchanged). At AR 0.4, SR 2: 0.577 → 0.530.
- **Requirements:** the rule must be registered before look 1 and must apply at every look; it is not a
  boundary change. ACF(1) is already recorded by C4 (`forward_eval.py:274`, `autocorr`).
- **Residual limit:** beyond AR ≈ 0.6, or with long-memory dependence, no claim is made. If ACF(1) > 0.6,
  the look is reported as "not decidable (dependence outside the calibrated range)".

### B. Extraction on real historical data (no forward observations) → **PASS**

Scripts: `review_realdata.py` (pseudo start 2022-06-30 20:00) and `review_realdata2.py` (pseudo start
2018-06-30 20:00, dev data < 2023-01-01). Both use an in-memory `dataclasses.replace` of the entry; the
league is untouched.

| Check | Result |
|---|---|
| Equity parity `_extract` vs `league.engine_run` | max \|Δ\| = **0.0** |
| Trades vs independent fill log (wrapping `SimSpotVenue.rebalance`, stamped per orchestrator step) | **9 = 9** (2022 H2) and **231 = 231** (2018–2022); 0 fills before the pseudo start |
| Missing bars | `missing_bar_share` 0/3312 = independent grid count 0/3312 |
| Days without any bar | 0 |
| Hard stop at 25% | not triggered; engine and reconstruction consistent (dev path max drawdown ≈ 11.6%) |

**Synthetic vs real return structure:** real returns are far more extreme than any audited scenario.

| Feature | Real dev returns | Audited scenarios |
|---|---|---|
| Zero-return days | 66% overall, **31–96%** per year and per 365-day window | none like this |
| Skewness (all days) | 3.5 | – |
| Excess kurtosis (all days) | **63** | t₃ the extreme case |
| Excess kurtosis (non-zero days, per year) | up to 31.8 | – |
| Long-run/sample variance ratio | 1.44 | – |
| Trades per 365-day window | 13–105; **16% of windows < 30** | – |

- **Effect on type-I error:** none. The bootstrap of this structure gives 2.2–2.9%, conservative.
- **Effect on the interim:** this structure causes **M1**, a left-skewed z distribution. When the rare
  large positive days are absent, the mean is negative and the HAC SE is small.
- **Effect on decidability:** at the current trade frequency, look 1 has a material chance (≈ 1 in 6
  in dev history) of being **not decidable** for < 30 trades. This is allowed (α is carried to the
  final look, `forward_eval.py:424-426`), but it should be expected.

### C. Damage stop → **no bypass found; semantics to be stated (m5)**

**Ordering** (`crypto_ai/core/engine.py:110-139`; `crypto_ai/core/risk.py:50, 59-61`):
1. the engine marks pre-trade equity;
2. it updates the all-time high;
3. it halts at ≥ 25%;
4. then it trades.

The reconstruction (`forward_eval.py:336-356`) uses post-trade equity:
- post-trade equity ≤ pre-trade equity, by fees;
- so the engine's ATH ≥ the reconstruction's ATH.

The two can disagree by a few basis points at a threshold crossing. Because the trigger is **engine
flag OR reconstructed drawdown** (`forward_eval.py:353`), a disagreement can only add a trigger, never
remove one. The `consistent` field then reads false; **the protocol should say that this is expected at
edge cases and is not an error.**

**Provoked halts** (spec copy, thresholds 3.5–10.4%, review only):
- engine and reconstruction flag the **same bar** in all 4 cases;
- drawdown at detection **overshoots** the threshold, e.g. 5.07% at a 3.47% threshold, because
  detection happens at 4h closes.

**Can missing bars hide a ≥ 25% drawdown?** Only an intra-gap drawdown that fully recovers before data
resume. The engine cannot see it either, so it is not part of the frozen strategy's equity (consistent
with `intrabar_stops = false`).
- A gap that ends lower appears at the catch-up bar in both.
- A gap at the evaluation date is reported as "incomplete".

**Other bypass paths:**
- The engine's ATH starts at 0 but is set to initial cash at the first observed bar (no positions
  before `trade_after`), so it matches `max(initial_cash, …)`.
- The engine's 15% `max_drawdown` cooldown makes a 25% hit unlikely, but it does not affect detection.

**State in Amendment 2:**
- the trigger is evaluated at 4h closes;
- the reported drawdown at detection may exceed 25%;
- `consistent = false` with `triggered = true` is a valid stop.

### D. Missing data, spacing and information fraction → **acceptable; model unrealistic (m3)**

**Spacing.** `daily_returns` (`forward_eval.py:297-310`) does **not** drop a missing day. The next
observed day's return spans both days (last/previous observed equity). So the series is **not equally
spaced in time**: some observations are 2–3-day returns with about 2–3× the variance.
- Bartlett HAC is robust to this heteroskedasticity.
- The lag window is counted in observations rather than days, a mismatch of ≤ 5% of rows.
- The mean is taken per observation, not per day; under H₀ this is unbiased.
- The effect on size at ≤ 5% merged days is second order.

**Information fraction.** Because merged returns keep the whole-period variance, true information is
closer to **calendar days** than to observed days.
- Using T_obs/730 misstates ρ only slightly. For example, all gaps in year 1 (T₁ = 347, T₂ = 712) give
  ρ_used = 0.698 against a true ρ ≈ 0.707.
- The effect on c₂ is in the third decimal.
- The definition is acceptable because it is pre-specified. Calendar information would be equally
  valid; **do not switch now**.

**Realism of the missing-bar simulation:**
- `audit2_sim.py:111-125` and `audit2_gap_precision.py:13-17` **delete** 1–3-day blocks (≈ 5% of days)
  and drop their returns, which differs from the implementation (merging).
- On real data, whole days without any bar are **0** in 2018–2022. Binance outages are hours long, so
  they show up as intraday missing bars that do not remove days. The engine marks absent symbols at
  their last price.
- The simulated scenario is therefore pessimistic about information loss and irrelevant in practice.
- **The realistic risk is different:** at an evaluation date, Binance Vision daily files may not yet be
  published. This would push the missing share above 5% and make a look "not decidable" for clerical
  reasons. **Amendment 2 should fix a data-freeze rule:** for example, evaluate the window [FIRST_DAY,
  look end) no earlier than 7 days after the look end, using whatever is published then.

### E. Power, futility and interpretation of non-significance → **correct formulas; diagnostics understated (m1)**

- **Formulas.** The power and CP formulas are correct (§3). CP ignores look 1, so it is a lower bound,
  as documented (`forward_eval.py:239-246`).
- **False futility is understated.** On the real structure it is **17.2%** at SR 1.0 and 2.4% at
  SR 2.0. The amendment table (`amendment_1.md:140-143`) and `SIM_DIAGNOSTICS` say 7.7–11.6% at SR 1.0.
  **Futility is non-binding**, so this costs no type-I error, but the stated cost is too optimistic.
- **False harm (M1).** 4.8% at SR 1.0, and 17.9% under H₀ against a nominal 1%. A "stop: harm" from
  the z rule therefore **cannot be read as 1%-level evidence of a negative edge**. Its realised error
  rate is ≥ 8% in every bootstrap variant.

**Can non-significance be evidence against the strategy?** Only weakly, and only against large
effects. With the real-structure operating characteristics, a final "not successful" has these
likelihood ratios against H₀:

| True net Sharpe | Likelihood ratio | Reading |
|---|---|---|
| 1.0 | (1 − 0.213)/(1 − 0.025) ≈ **0.81** | Almost uninformative |
| 2.0 | (1 − 0.785)/(1 − 0.025) ≈ **0.22** | Moderate evidence against SR ≥ 2 |

The v1/amendment wording "weak evidence" is correct and should be kept. **"Not successful" must never
be reported as "the strategy has no edge".**

A futility stop is weaker still: 17% of SR-1 strategies are stopped.

## 5. Required additional amendments (Amendment 2; register before the stated deadline; no boundary change)

| # | Deadline | Requirement |
|---|---|---|
| R1 (M1) | Before day 182 (2027-05-30) | Reclassify the HAC-z harm rule (z ≤ −2.326) as a **reported warning, not a stop**, with its realised H₀ rate (8–25% on the real structure) stated. The **25% hard stop** (engine flag OR reconstruction) remains the only binding harm stop. Alternative: keep a z-harm stop but calibrate its threshold to 1% under the pre-registered dev bootstrap (block 20) and register that number before day 182. The first option is simpler and introduces no new parameter |
| R2 (M3) | Before the first forward data are loaded for any evaluation | Anchor the registration immutably: commit and push v1, Amendment 1, the v2 JSON, `forward_eval.py`, the tests, the audits and this review (or an externally time-stamped bundle with the SHA-256 list). Add a test that pins the **literal** hashes of the amendment, the v2 JSON and `forward_eval.py`; the current test only checks that the current hash appears in a mutable note (`tests/test_forward_protocol.py:47-51`). The user decides how; this review commits nothing |
| R3 (M2) | Before look 1 (2027-11-29) | Pre-specify rule R (§4A), including "ACF(1) > 0.6 → not decidable" |
| R4 (m1) | Before day 182 | Replace or supplement `SIM_DIAGNOSTICS` and the amendment table with the real-structure operating characteristics (§3), so that futility and harm stops are interpreted with the correct error rates |
| R5 (m2) | Before day 182 | The interim z-based decisions (futility; harm if R1's alternative is chosen) require ≥ 15 forward trades and ≤ 5% missing bars; otherwise "continue (interim not informative)". The hard stop is unaffected |
| R6 (m4) | Before look 2 | Define the final outcome when look 2 is not decidable: "inconclusive", no extension and no re-test of the same window |
| R7 (m3) | Before day 182 | Data-freeze rule: each evaluation uses the data published by look end + 7 days. The missing-bar share is computed then and not re-run later with more data |
| R8 (m5) | Before day 182 | State the hard-stop semantics: 4h-close detection, overshoot, and that `consistent = false` with `triggered = true` is a valid stop |
| R9 (m6, m7) | With R2 | Disclosure note: (a) both registrations were recorded after START (2026-11-29 00:00) but before any candidate-feed bar after START existed locally; (b) the workspace contains post-START perps data from the separate perps research (`data_cache/velocity/*`, to 2026-11-29 10:00, fetched 2026-11-29 10:13 UTC), unrelated to the candidate's feed and not used by the protocol; (c) the v1 power table is superseded |

## 6. Code locations

| Finding | Location |
|---|---|
| M1 | `crypto_ai/research/forward_eval.py:47` (`HARM_Z`), `:402-408` (`decide_interim`), `:255-271` (`hac_z`); evidence in `research_log/forward_review/review_bootstrap_h0_results.json` and `review_interim_results.json` |
| M2 | `forward_eval.py:250-271` (fixed NW-auto lags, no dependence rule); `:274` (`autocorr`, reported only); evidence in `review_stats_results.json` (size) and `review_acf_rule_results.json` |
| M3 | `git status`: `forward_eval.py`, the protocol files, the tests and `forward_audit/` are untracked; `research_log/experiments.jsonl` is modified; `tests/test_forward_protocol.py:47-51` |
| m1 | `forward_protocol_ensemble_div10_amendment_1.md:140-143`; `forward_eval.py` `SIM_DIAGNOSTICS` |
| m2 | `forward_eval.py:402-408` (no trade or missing-bar check), compared with `:411-415` |
| m3 | `forward_eval.py:297-310`; `research_log/forward_audit/audit2_sim.py:111-125`; `audit2_gap_precision.py:13-17` |
| m4 | `forward_eval.py:424-426` (returns "not decidable" for look 2 with no defined consequence) |
| m5 | `forward_eval.py:336-356`; `crypto_ai/core/engine.py:110-139`; `crypto_ai/core/risk.py:50, 59-61` |
| m6 | `research_log/experiments.jsonl` (recorded 2026-11-30T09:15 and 14:17); `data_cache/velocity/` |

## 7. Reproduction (development data only, no network)

```text
python3 research_log/forward_review/review_realdata.py      # B parity/trades/missing, pseudo start 2022-06-30
python3 research_log/forward_review/review_realdata2.py     # structure 2018-2022, rolling windows, provoked halts
python3 research_log/forward_review/review_stats.py         # boundaries, MC alpha, AR 0.3-0.5 / trend size, power
                                                            # (its last section, CP / trend futility, hit the 30-min
                                                            #  timeout and was not saved; covered by review_interim.py)
python3 research_log/forward_review/review_bootstrap_h0.py  # size on the candidate's demeaned returns (seed 777000900)
python3 research_log/forward_review/review_acf_rule.py      # rule R (seed 777001000)
python3 research_log/forward_review/review_interim.py       # CP check, interim OC on the real structure (seed 777002000)
```

## 8. Confirmation

- **The forward test remains at zero observations.** No bar with an open time after 2026-11-28 20:00 UTC
  exists in the candidate's data cache.
- No network was used and no data was fetched.
- No forward evaluation was run.
- No source file, protocol parameter, registry line, candidate, benchmark or league file was modified.
- Nothing was committed or pushed.
- The only files added are this report and `research_log/forward_review/` (review scripts and their
  result JSONs).
