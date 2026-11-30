# Forward protocol, Amendment 2: "BIN ensemble gediversifieerd (10)" (30-11-2026)

**Status:** registered before any forward observation, and **append-only**.
- The v1 protocol, its JSON, Amendment 1, the v2 JSON and `crypto_ai/research/forward_eval.py` are **not
  modified**. All are pinned by literal SHA-256 in `tests/test_forward_protocol_a2.py`.
- This amendment implements requirements **R1–R9** of
  `research_log/forward_protocol_final_independent_review.md` (verdict PASS WITH CONDITIONS).

**Unchanged:**
- the candidate and the benchmark (code and spec hashes, `forward/league.json`);
- the strategy, agents, execution, orchestrator and league;
- the start time (forward = 4h bars opening strictly after 2026-11-28 20:00 UTC);
- the primary hypothesis H_FW (net Sharpe > 0, one-sided HAC z on daily net returns);
- the alpha-spending family (Lan-DeMets O'Brien-Fleming), the nominal α 0.035 and c₁ = 2.7626;
- the c₂ rule (c₂ = 1.8240 planned; recomputed with ρ = √(T₁/T₂); 1.8119 if look 1 is not held);
- look timing (calendar days 182 / 365 / 730), the information definition, the 30-trade and 5%
  missing-bar decidability rules, the futility rule (CP < 0.10 under SR 1.0, non-binding) and the 25% hard
  stop.

**Operative code:** `crypto_ai/research/forward_eval_a2.py`. It imports the frozen Amendment-1 statistics,
boundaries, extraction and damage reconstruction from `forward_eval.py` and replaces **only the decision
layer**.

**Effective criteria:** `research_log/forward_protocol_ensemble_div10_v3.json` (= `forward_eval_a2.criteria_dict()`).

## R1. Interim harm rule

- The interim HAC-z harm threshold **z ≤ −2.326 is a reported warning only**. It is never a stop.
- **The only binding harm stop is the 25% hard stop:** engine `halted` flag OR reconstructed drawdown ≥ 25%
  (R8).
- Every evaluation record keeps the warning (`harm_warning_z`). The Amendment-1 decision for the same data
  is kept beside it (`amendment_1_record`) for traceability; it is not operative.

**Reason:** on the candidate's own return structure, the HAC-z rule fires on 7.6–25% of zero-edge paths
(nominal 1%), so it is not a 1% test.

## R2. Immutable registration

The registration is anchored in three independent ways.

1. **Literal hash pins in a test** (`tests/test_forward_protocol_a2.py`):
   - the earlier artefacts are pinned as literals;
   - the Amendment-2 artefacts are pinned through `research_log/forward_amendment2/PINNED_SHA256.json`,
     whose own SHA-256 is a literal in the test;
   - the byte prefix of `research_log/experiments.jsonl` up to and including the Amendment-1 line is pinned
     (append-only check).
2. **An append-only registry line** `forward-protocol-ensemble-div10-amendment-2-20261130` (n_trials 0). It
   holds the hash of the pin file and of this document's companion files.
3. **A git commit pushed to `origin/claude/crypto-trading-ai-agents-gk3rel`**, done before any forward
   evaluation loads forward data.

Hash manifest of the earlier artefacts this amendment relies on (unchanged):

| Artefact | SHA-256 |
|---|---|
| `forward_protocol_ensemble_div10.md` (v1) | `152c21c4bc91e4c24c7d16794634099d0d935235a65dff796039b146d8b277da` |
| `forward_protocol_ensemble_div10.json` (v1) | `0dc9852d83c376693729114fb79ca62207b370ad63fda50d53b1af642ed70aa2` |
| `forward_protocol_ensemble_div10_amendment_1.md` | `dc495b4381248c609d8fa1b80452a6807733620279044bf32fa5c427d3107cf3` |
| `forward_protocol_ensemble_div10_v2.json` | `829dcf7d7c61df6ee6106cc5c93b3b4a0689b613e908b87215197880c71feaf4` |
| `crypto_ai/research/forward_eval.py` (Amendment 1) | `1f2e2999c448d2dd5094dabfbfbbe86702801774bd90517cfd19e63a1b1f0eb7` |
| `forward_protocol_independent_audit.md` | `99e348c0fc3dd21fe600b6b0114b8b812d28a8774b3e00d18eb49b5a4a78fec4` |
| `forward_protocol_independent_audit_2.md` | `3b9a933c88bc477924b08b1e35f3714eff499aedd814175fbbeee1f3d4feb6b0` |
| `forward_protocol_final_independent_review.md` | `7c6828d911ff34179ee6cce1749a0c8ada6dd1affc605df58823becbb042823d` |
| `forward_audit/audit2_results.json` | `d8331da418fc29fb7fd35bd3d5a4e953837abdc292cc4ea394f1d3816e848faf` |
| `forward_audit/audit2_gap_precision.json` | `b2c2b05c8f1aceedd27410afaa45fd81f7f7b336a7537a0f0ce9b46f3dd185c0` |
| `forward_review/review_interim_results.json` | `13b17d448ee7239c29a6b53885221dd61eb6f1b96ddba255ca0b1748b49fa9ca` |
| `forward_review/review_bootstrap_h0_results.json` | `1830a3c4e5366708b3617d134700f33347789cd95cbcd316ced6a53cd448e459` |
| `forward_review/review_acf_rule_results.json` | `55b3d9d107111f3bebfbb0c6bfd7f493e31f0976a4c277f161ea4377a4a37cc2` |

The Amendment-2 artefacts are listed with their hashes in `forward_amendment2/PINNED_SHA256.json`:
- `forward_eval_a2.py`;
- `a2_validation.py` and its results JSON;
- this document;
- the v3 JSON.

## R3. Rule R (autocorrelation), at every formal look

At look 1 (calendar day 365) and look 2 (calendar day 730), on that look's observed daily net returns:

| Sample ACF(1) | Test statistic |
|---|---|
| ≤ 0.30 | The registered NW-auto HAC z (Bartlett, lags ⌊4(T/100)^(2/9)⌋) |
| > 0.30 | **z_R = min(z_NW-auto, z_Andrews, z_weekly)** |
| > 0.60 | The look is **not decidable (dependence outside the calibrated range)** |

Definitions:
- **z_Andrews:** Bartlett HAC with the Andrews (1991) AR(1) plug-in bandwidth ⌊1.1447 (a₁T)^(1/3)⌋, where
  a₁ = 4ρ²/((1−ρ)²(1+ρ)²), ρ = ACF(1) clipped to ±0.97, capped at T//4.
- **z_weekly:** NW-auto HAC z of non-overlapping sums of 7 consecutive observed daily returns, starting at
  the first observed day; a remainder of fewer than 7 is dropped.
- All three statistics must be finite.

Consequences of "not decidable":
- **at look 1:** α is carried and the final look uses c₂ for "look 1 not held";
- **at look 2:** the outcome is *inconclusive* (R6).

**Boundaries are unchanged.** The interim is not a formal look and uses the registered statistic.

**Validation** (`research_log/forward_amendment2/a2_validation.py`, seed 20301130): 40,000 AR(1) paths per
cell. The vectorised code path is independent (from `research_log/forward_review/review_stats.py`). Wilson
95% CIs.

| AR(1) | Amendment 1 (registered) | Amendment 2 (Rule R) | 95% CI (A2) | Look 1 not decidable | Final not decidable |
|---|---|---|---|---|---|
| 0.0 | 0.0360 | 0.0360 | [0.0342, 0.0379] | 0 | 0 |
| 0.1 | 0.0372 | 0.0372 | [0.0354, 0.0391] | 0 | 0 |
| 0.3 | 0.0466 | 0.0433 | [0.0413, 0.0453] | 0 | 0 |
| 0.4 | **0.0502** [0.0481, 0.0524] | 0.0413 | [0.0394, 0.0433] | 0.00003 | 0 |
| 0.5 | **0.0544** [0.0523, 0.0567] | 0.0423 | [0.0403, 0.0443] | 0.006 | 0.0003 |
| 0.6 | **0.0660** [0.0636, 0.0685] | 0.0318 | [0.0301, 0.0335] | 0.43 | 0.45 |

Further checks:
- **Upper 95% bound:** at most **0.0453** across AR 0–0.6 (target: < 0.05). Met.
- **Production parity:** `forward_eval_a2.decide_look`, run path by path on 600 paths per cell (3,600 in
  total), reproduces the vectorised decision with **0 mismatches**.
- **corr(Z₁, Z₂):** 0.703–0.710 (theory 0.707).
- **Missing whole days**, with the implementation's merge semantics (≈ 5% of days, merged into the next
  observed day; boundaries from the actual schedule): iid 0.0349 [0.0324, 0.0375]; AR 0.3 0.0421
  [0.0394, 0.0449].

**Power cost** (10,000 paths per cell; registered statistic → Rule R):

| Scenario | Registered | Rule R |
|---|---|---|
| iid, SR 1.0 | 0.346 | 0.346 |
| iid, SR 2.0 | 0.842 | 0.842 |
| AR 0.3, SR 2.0 | 0.642 | 0.624 |
| AR 0.4, SR 2.0 | 0.579 | 0.531 |
| AR 0.5, SR 2.0 | 0.500 | 0.444 |

## R4. Operating characteristics, by source

The earlier numbers are **kept, not overwritten**.

| Source | Where | Status |
|---|---|---|
| (a) Synthetic, Amendment-1 rules | `forward_eval.SIM_DIAGNOSTICS` / `forward_audit/audit2_results.json` | Historical; understated the false stops on the real structure |
| (b) Real-data bootstrap, Amendment-1 rules (final review) | `forward_review/review_interim_results.json`; `forward_eval_a2.OPERATING_CHARACTERISTICS` | Reference |
| (c) Expected under Amendment 2 | `forward_amendment2/a2_validation_results.json`; `forward_eval_a2.EXPECTED_OC_A2` | Operative |

**Reference values from (b)**, under the candidate's demeaned development return structure:

| | H₀ | True SR 1.0 | True SR 2.0 |
|---|---|---|---|
| False interim harm | 17.9% | 4.8% | – |
| False futility | – | 17.2% | 2.4% |
| Success with the Amendment-1 interim rules | – | 21.3% | 78.5% |

**How (c) was computed:**
- a stationary bootstrap (mean block 20) that resamples **(daily net return, daily fill count) jointly**
  from the development split (pseudo start 2018-06-30, data < 2023-01-01; 1,645 days, 231 fills);
- 20,000 paths per cell;
- two H₀ constructions: **D** demeans all days (as in the review); **S** shifts only the non-zero days, so
  that flat days stay exactly 0 (the candidate is flat on 66% of days);
- the hard stop is approximated on **daily** closes, so these hard-stop rates are **lower bounds** (the
  protocol checks 4h closes).

**(c) Results:**

| Quantity (A2 rules) | H₀ (D / S) | SR 1.0 (D / S) | SR 2.0 (D / S) |
|---|---|---|---|
| Interim not informative (< 15 trades) | 16.2% | 16.5% | 17.2% |
| Interim harm **warning** (informative interims) | 9.8% / 4.5% | 2.0% / 0.8% | 0.0% / 0.0% |
| Interim futility stop (non-binding) | 28.3% / 28.5% | 14.3% / 13.4% | 2.0% / 3.4% |
| Look 1 not decidable (< 30 trades, hard stop or ACF > 0.6) | 14.0% / 12.3% | 7.9% / 7.9% | 8.1% / 8.1% |
| **No formal final decision** (hard stop by day 730 or not decidable) | **40.8% / 27.3%** | 2.4% / 1.7% | 0.0% / 0.0% |
| Success, futility ignored | 2.53% / 1.35% | 23.0% / 23.2% | 79.4% / 74.7% |
| Success, futility followed | 2.40% / 1.29% | 21.9% / 22.2% | 78.5% / 73.3% |

- **Type-I error on the real structure** (blocks 5/20/60, both constructions): at most 2.93%; largest upper
  95% bound 3.17%.
- **A zero-edge strategy at this volatility reaches the 25% hard stop within two years on 23–47% of
  paths.** A hard stop is therefore expected and is not by itself evidence of a negative edge. It is a
  risk-management stop; the candidate is then no longer formally evaluated.

**Interpretation, unchanged:**
- A final "not successful" or "inconclusive" is **weak evidence**: likelihood ratio ≈ 0.8 against SR 1.0 and
  ≈ 0.21–0.26 against SR 2.0.
- It is never reported as "the strategy has no edge".

## R5. Minimum observations at the interim

The interim z-based decisions (futility, and the harm warning's interpretation) require **≥ 15 forward
trades** and a **missing-bar share ≤ 5%**. Otherwise the decision is **"continue (interim not
informative)"**. The 25% hard stop is binding regardless of these conditions.

## R6. Final look not decidable → inconclusive

If look 2 is not decidable, for any of these reasons:
- fewer than 30 trades;
- more than 5% missing bars;
- calendar day < 730;
- T₂ ≤ T₁;
- ACF(1) > 0.60;
- an incomplete data freeze;

then **the outcome is INCONCLUSIVE**:
- **no extension** of the observation window;
- **no repeated test** of the same window;
- **no reselection** of the candidate or the benchmark.

## R7. Data freeze

| Evaluation | Window end (exclusive) | Data freeze |
|---|---|---|
| Interim (day 182) | 2027-05-30 | 2027-06-06 00:00 UTC |
| Look 1 (day 365) | 2027-11-29 | 2027-12-06 00:00 UTC |
| Look 2 (day 730) | 2028-11-28 | 2028-12-05 00:00 UTC |

The freeze time of each evaluation is its **window end + 7 calendar days**.
- Only data acquired no later than the freeze time is used. The evaluation runs at or after the freeze time.
- The dataset is then **frozen**: `forward_eval_a2.freeze_manifest` records the look end, the freeze time,
  the evaluation time and every source file with its SHA-256, size and acquisition time.
- The missing-bar share is computed on that frozen set, and is recorded with it.
- If completeness fails at the freeze (more than 5% missing bars), the look is **not decidable**.
- **No data is ever added to an already evaluated window.** `verify_freeze` re-checks that the files are
  byte-identical.

## R8. Hard-stop semantics (documentation; the frozen engine is unchanged)

- **Detection:** at 4h candle closes. Intrabar lows are not used (`intrabar_stops = false`).
- **Overshoot:** the realised drawdown at detection **can exceed 25%**. The reported drawdown is the one at
  detection.
- **Trigger:** engine `halted` flag **OR** reconstructed drawdown ≥ 25% from the all-time-high equity
  (initial cash, then the running maximum per 4h bar).
- **Permanence:** the trigger is permanent.
- **Consistency:** a consistency mismatch does not cancel a triggered stop. **`triggered = true` with
  `consistent = false` is a valid stop.** Such a mismatch can arise because the engine checks pre-trade
  equity and the reconstruction uses post-trade equity.

## R9. Disclosure

1. **Timing of the registrations.** Both registrations (v1 at 2026-11-30 09:15 UTC; Amendment 1 at
   2026-11-30 14:17 UTC), and this Amendment 2, occurred after the nominal START (first forward UTC day
   2026-11-29 00:00 UTC). Each occurred before any candidate-feed bar after START was locally available:
   the newest candidate-feed 4h bar in `data_cache/binance/{spot,futures}/…/4h/` opens 2026-11-28 20:00 UTC.
2. **Post-START perpetuals data.** The workspace contains post-START perpetuals data in
   `data_cache/velocity/*`: candles up to 2026-11-29 00:00 UTC and funding up to 2026-11-29 10:00 UTC,
   fetched 2026-11-29 10:13 UTC.
3. **That data belongs to separate perpetuals research** and was not used by the candidate, the benchmark,
   the forward protocol or any of its calibrations or decisions.
4. **The v1 power table is superseded** by the operating characteristics in R4(c).

## Changelog

| Item | v2 (Amendment 1) | v3 (Amendment 2) |
|---|---|---|
| Interim harm z ≤ −2.326 | Stop | **Warning only** |
| Interim z-decisions | Always | **Only with ≥ 15 trades and ≤ 5% missing** |
| Look statistic | NW-auto HAC z | **Rule R** |
| Final not decidable | "not decidable" | **INCONCLUSIVE**, no extension, re-test or reselection |
| Data | Not specified | **Freeze at look end + 7 days**, hash-pinned |
| Hard stop | As implemented | **Semantics stated** (no code change) |
| Operating characteristics | Synthetic only | **Labelled by source; real-structure expectations added** |
| Integrity | Registry note | **Literal hash pins, pin file, registry line, pushed commit** |
