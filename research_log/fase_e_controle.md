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

## Punt ter beslissing: de formule voor de liquidatieprijs

Bij het implementeren bleek de geregistreerde formule een eerste-orde-benadering:
P_liq = P_entry × (1 + M/N − mm).

De exacte voorwaarde (margin-equity = mm × huidige notional) geeft
P_liq = P_entry × (1 + M/N) / (1 + mm). Die ligt **lager**, dus de liquidatie komt eerder: dat is
conservatiever. Bij 1× hefboom en een onderhoudsmarge van 2,5% is dat +95,1% in plaats van +97,5%.
Bij 2× is het +46,3% in plaats van +47,5%.

De code ondersteunt beide (`CarryConfig.liq_formula`). De standaard is de **geregistreerde**
formule ("protocol"). Voorstel: vóór de runs per amendement overstappen op "exact". Dat is
conservatiever en vraagt geen keuze op basis van resultaten. Alleen met jouw akkoord.
