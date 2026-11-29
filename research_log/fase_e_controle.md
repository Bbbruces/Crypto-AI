# Fase E: controle van protocol en tests (29-11-2026, vóór enige run)

**Protocol:** `research_log/fase_e_protocol.md`, geregistreerd als `fase-e-protocol-final-20261129`.
- SHA-256 `8cb3daf24e16fb9ad0f8757019aca85f2cf0bb72383bf748d2e9e75529c334d3`.
- De test `test_protocol_hash_is_registered` faalt zodra het bestand na registratie verandert.

**Status:** er is geen development- of validation-run gedaan. Alleen code en tests op synthetische
data, plus de T7-reproductie op de bestaande cache van fase D.

| Aanpassing | Code | Test(s) |
|---|---|---|
| 1. Risicobudget: k en c alleen op development, bevroren, dezelfde op validation | `stats_e.overlay_factors` / `apply_overlay`; `fase_e_study.development()` schrijft `fase_e_frozen.json`, `validation()` leest die alleen | `test_overlay_factors_frozen_on_development_and_reused`: sleeve-vol = 25% van de benchmark-vol, combinatie-vol = benchmark-vol op development; op validation dezelfde k en c, ook al zou een herschatting anders uitvallen |
| 2. Sharpe-conventies: dag (√365), week (volledige ma–zo-weken, √52), Lo (niet-geannualiseerde dag-SR × η, q = 365, ρ₁…ρ₁₀), de laagste telt; gespreide reeks alleen als gevoeligheid; verouderde dagen gemarkeerd | `stats_e.sharpe_day/week/lo/sharpe_set`, `spread_blocks`; `fase_e_study.evaluate` rapporteert `sharpe`, `sharpe_spread_sensitivity` en `stale_valuation_days` apart | `test_daily_and_weekly_sharpe_conventions`, `test_lo_correction_formula_and_annualisation` (handmatige η voor AR(1) φ = 0,3; zonder autocorrelatie η = √365), `test_lo_negative_denominator_is_flagged`, `test_spread_is_sensitivity_only_and_keeps_total` |
| 3. Nultests: 999 per primaire kandidaat, vaste seeds, Holm over 5, 17 configuraties in de DSR | `stats_e.permute_scores`, `seed_for`, `holm`; `carry_e.timing_schedule`; `fase_e_study.N_NULL = 999`, `CELLS` (17) | `test_permutation_only_among_members_and_seeded`, `test_timing_schedule_keeps_count_and_durations`, `test_holm` (handmatig nagerekend) |
| 4. Validation-halfjaren 2023H1, 2023H2 en 2024H1 alle drie positief | `fase_e_study.CAL["validation"]` en eis `3b_calendar` | `test_calendar_rule_periods` |
| Betrouwbaarheidsintervallen (informatief) | `stats_e.block_bootstrap_ci` (blokken van 21 dagen, of 3 weken voor de week-Sharpe; 2.000 keer; seed 20261129) | `test_newey_west_and_bootstrap_ci_reproducible` |
| Validation maar één keer en alleen na development | `fase_e_study.validation()` met een ledger | `test_validation_is_locked_to_dev_survivors_and_runs_once` |
| H-B-liquidatiemodel: trigger op de high, ongehedgede spotdag, buffer, funding op gatdagen | `carry_e.py` (nieuw; T7's `carry_v2` is **ongewijzigd**) | `test_liquidation_price_formulas`, `test_one_x_survives_a_move_that_liquidates_two_x`, `test_unhedged_spot_day_after_liquidation`, `test_buffer_cuts_both_legs_and_restores_distance`, `test_funding_received_also_on_gap_days_and_reproducible` |
| T7 blijft reproduceerbaar | `phase_d_sources.carry_v2` niet aangeraakt | `test_t7_reproduces_with_the_old_function` (bitgelijk met de opgeslagen T7-reeks) |

## Amendement 1 (geregistreerd vóór enige run)

`research_log/fase_e_amendement_1.md`, register `fase-e-amendement-1-20261129`:
- SHA-256 van het amendement: `b681fb08a572098e764cb4f003a4fb0f5022959d5eb2e3c9717f1abf74457604`;
- gecombineerde SHA-256 (protocol + amendement): `0275c6829f19438419bca447de31ef3ae3c1371545d67d98258e06017012d886`;
- het protocolbestand is ongewijzigd (SHA-256 `8cb3daf2…334d3`).

| Amendement | Code | Test(s) |
|---|---|---|
| A1: exacte liquidatieprijs P_liq = P_entry (1 + M/N)/(1 + mm) primair voor E4 en E5. De benadering blijft alleen voor reproductie | `carry_e`: standaard `liq_formula="exact"` in `CarryConfig`, `liq_price` en `buffer_cut`; `fase_e_study.trial` geeft `"exact"` expliciet door | `test_liquidation_price_formulas`, `test_hand_calculation_exact_liquidation_1x_2x` (1× en 2×, mm 2,5% en 5%; ook gecontroleerd in de simulator), `test_protocol_formula_still_reproducible_but_not_default` |
| A1: M bevat de instapkosten, de funding en de margewijzigingen | `carry_e(..., trace=...)` legt per dag M, N, P_entry, P_liq en de funding vast | `test_margin_M_includes_funding_and_costs` (1× en 2×, stijgende koers, funding = N·P/P_entry·f), `test_margin_M_after_buffer_cut_is_rebased` (M′ = Me + φS − kosten, N′ = (1−φ)N, P_entry′ = P; afstand exact 6σ), `test_funding_received_also_on_gap_days_and_reproducible` |
| A2: eis 5 (Holm-nul + DSR) alleen afwijzend op development; DSR op validation alleen informatief; geen significantietoets op validation | `fase_e_study.evaluate`: `5_null_dsr` alleen op development, plus `dsr_role`; `validation()` berekent de DSR alleen ter informatie, met de trialtelling en celvariantie van development | `test_criterion_5_rejects_on_development_only` |
| Registratie | `research_log/experiments.jsonl` | `test_protocol_hash_is_registered`, `test_amendment_hash_is_registered` |

**Reikwijdte van A1:** de formule is exact binnen het beschreven isolated-margin model. Er wordt niet
beweerd dat dit de volledige liquidatie-engine van Binance is (getrapte onderhoudsmarges, mark price,
verzekeringsfonds, ADL).
